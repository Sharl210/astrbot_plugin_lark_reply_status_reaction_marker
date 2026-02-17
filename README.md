# AstrBot Lark Reply Status Reaction Marker

独立插件：在 Lark 回复生命周期中做状态表情切换。

## 功能

- 仅在“完整回复最终完成”时触发（中途工具调用/中断不触发）
- 以 `on_llm_response` 作为触发注入点
- 可按配置先清除系统预回应表情，再贴结束表情
- 同时覆盖普通回复与流式回复发送路径

## 配置

| 配置项 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `pre_reply_emoji_code` | string | `""` | 用于清除系统预回应表情：留空=不清除；填写表情代码=仅清除此代码；填写 `all/ALL/All`=清空该消息全部表情 |
| `finish_emoji` | string | `OK` | 模型结束输出时添加的表情代码，留空表示不贴结束表情 |

表情代码浏览：[飞书官方 Emoji 列表](https://open.feishu.cn/document/server-docs/im-v1/message-reaction/emojis-introduce)

## 验证

触发一次 Lark 回复（普通或流式），检查以下行为：

1. 回复结束时触发处理。
2. 若 `pre_reply_emoji_code` 有值，先按规则清除预回应表情。
3. 若 `finish_emoji` 非空，最后贴结束表情。
