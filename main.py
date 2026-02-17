from __future__ import annotations

import asyncio
from typing import Any

from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, filter
from lark_oapi.api.im.v1 import (
    CreateMessageReactionRequest,
    CreateMessageReactionRequestBody,
    DeleteMessageReactionRequest,
    ListMessageReactionRequest,
)
from lark_oapi.api.im.v1.model import Emoji


class Main(star.Star):
    _VERSION = "0.3.6"

    def __init__(self, context: star.Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}

        self.pre_reply_emoji_code = str(
            self._cfg_get("pre_reply_emoji_code", "") or ""
        ).strip()
        self.finish_emoji = str(self._cfg_get("finish_emoji", "OK") or "").strip()

        logger.info(
            f"[stream_marker_cleanup] Plugin loaded successfully, version={self._VERSION}"
        )
        logger.info(
            "[stream_marker_cleanup] Effective config: "
            f"pre_reply_emoji_code='{self.pre_reply_emoji_code}', "
            f"finish_emoji='{self.finish_emoji}'"
        )

    def _cfg_get(self, key: str, default: Any) -> Any:
        cfg = self.config
        if isinstance(cfg, dict):
            return cfg.get(key, default)

        getter = getattr(cfg, "get", None)
        if callable(getter):
            try:
                value = getter(key)
                return default if value is None else value
            except Exception:
                pass

        try:
            value = cfg[key]
            return default if value is None else value
        except Exception:
            return default

    def _normalize_message_id(self, message_id: Any) -> str:
        if message_id is None:
            return ""
        return str(message_id).strip()

    def _get_im(self, event_obj: Any):
        lark_client = getattr(event_obj, "bot", None)
        if lark_client is None:
            return None
        im = getattr(lark_client, "im", None)
        if im is None or getattr(im, "v1", None) is None:
            return None
        if getattr(im.v1, "message_reaction", None) is None:
            return None
        return im

    async def _add_reaction(
        self, event_obj: Any, message_id: str, emoji_type: str
    ) -> str:
        if not message_id or not emoji_type:
            return ""
        im = self._get_im(event_obj)
        if im is None:
            return ""

        request = (
            CreateMessageReactionRequest.builder()
            .message_id(message_id)
            .request_body(
                CreateMessageReactionRequestBody.builder()
                .reaction_type(Emoji.builder().emoji_type(emoji_type).build())
                .build()
            )
            .build()
        )

        try:
            response = await im.v1.message_reaction.acreate(request)
            if not response.success():
                logger.warning(
                    f"[stream_marker_cleanup] add reaction failed: emoji={emoji_type}, "
                    f"message_id={message_id}, code={response.code}, msg={response.msg}"
                )
                return ""
            data = getattr(response, "data", None)
            return str(getattr(data, "reaction_id", "") or "") if data else ""
        except Exception as e:
            logger.warning(
                f"[stream_marker_cleanup] add reaction exception: emoji={emoji_type}, "
                f"message_id={message_id}, err={e}"
            )
            return ""

    async def _remove_reaction(
        self, event_obj: Any, message_id: str, reaction_id: str
    ) -> bool:
        if not message_id or not reaction_id:
            return False
        im = self._get_im(event_obj)
        if im is None:
            return False

        request = (
            DeleteMessageReactionRequest.builder()
            .message_id(message_id)
            .reaction_id(reaction_id)
            .build()
        )

        try:
            response = await im.v1.message_reaction.adelete(request)
            if response.success():
                return True
            logger.warning(
                f"[stream_marker_cleanup] remove reaction failed: {response.code} - {response.msg}"
            )
            return False
        except Exception as e:
            logger.warning(f"[stream_marker_cleanup] remove reaction exception: {e}")
            return False

    async def _list_reaction_ids(
        self, event_obj: Any, message_id: str, reaction_type: str | None = None
    ) -> list[str]:
        im = self._get_im(event_obj)
        if im is None:
            return []

        ids: list[str] = []
        page_token = ""

        while True:
            builder = (
                ListMessageReactionRequest.builder()
                .message_id(message_id)
                .page_size(50)
                .user_id_type("open_id")
            )
            if page_token:
                builder = builder.page_token(page_token)
            if reaction_type:
                builder = builder.reaction_type(reaction_type)
            request = builder.build()

            try:
                response = await im.v1.message_reaction.alist(request)
            except Exception as e:
                logger.warning(f"[stream_marker_cleanup] list reaction exception: {e}")
                break

            if not response.success():
                logger.warning(
                    f"[stream_marker_cleanup] list reaction failed: code={response.code}, msg={response.msg}"
                )
                break

            data = getattr(response, "data", None)
            items = getattr(data, "items", []) if data else []
            for item in items or []:
                rid = getattr(item, "reaction_id", "")
                if rid:
                    ids.append(str(rid))

            has_more = bool(getattr(data, "has_more", False)) if data else False
            page_token = str(getattr(data, "page_token", "") or "") if data else ""
            if not has_more or not page_token:
                break

        return ids

    async def _clear_pre_reply_reactions(self, event_obj: Any, message_id: str):
        code = self.pre_reply_emoji_code
        if not code:
            return

        reaction_type = None if code.lower() == "all" else code
        ids = await self._list_reaction_ids(event_obj, message_id, reaction_type)
        for rid in ids:
            await self._remove_reaction(event_obj, message_id, rid)

    async def _on_reply_finished(self, event_obj: Any, reply_message_id: str):
        reply_message_id = self._normalize_message_id(reply_message_id)
        if not reply_message_id:
            return

        await self._clear_pre_reply_reactions(event_obj, reply_message_id)

        finish_emoji = self.finish_emoji
        if finish_emoji:
            await self._add_reaction(event_obj, reply_message_id, finish_emoji)

    def _extract_reply_message_id(self, event: AstrMessageEvent, resp: Any) -> str:
        # Prefer resp: it is more likely to represent the outgoing reply.
        for attr in ("message_id", "msg_id", "reply_message_id", "sent_message_id"):
            mid = self._normalize_message_id(getattr(resp, attr, None))
            if mid:
                return mid

        if isinstance(resp, dict):
            for key in ("message_id", "msg_id", "reply_message_id", "sent_message_id"):
                mid = self._normalize_message_id(resp.get(key))
                if mid:
                    return mid

        # As a last resort, try event (may point to incoming msg, so risky)
        mo = getattr(event, "message_obj", None)
        return self._normalize_message_id(getattr(mo, "message_id", None))

    @filter.on_llm_response()
    async def on_llm_response(self, event: AstrMessageEvent, resp: Any):
        # Never touch the reply body. Always return resp unchanged.
        if event.get_platform_name() != "lark":
            return resp

        try:
            reply_message_id = self._extract_reply_message_id(event, resp)
            if not reply_message_id:
                return resp

            # Don't await network calls here; schedule in background to avoid吞字.
            asyncio.create_task(self._on_reply_finished(event, reply_message_id))
        except Exception as e:
            logger.warning(f"[stream_marker_cleanup] on_llm_response hook failed: {e}")

        return resp
