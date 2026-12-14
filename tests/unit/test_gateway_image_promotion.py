from xdsh.ops.model_gateway import _promote_tool_result_images


def test_promotes_tool_result_image_to_user_message() -> None:
    image = {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": "AA=="},
    }
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "read it"}]},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "reading"},
                {"type": "tool_use", "id": "call-1", "name": "read_image",
                 "input": {"file_path": "/tmp/x.jpg"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "call-1",
                 "content": [{"type": "text", "text": "image metadata"}, image]},
            ],
        },
    ]

    promoted = _promote_tool_result_images(messages)

    assert isinstance(promoted, list)
    assert not any(
        isinstance(block, dict) and block.get("type") == "tool_result"
        for message in promoted if isinstance(message, dict)
        for block in message.get("content", []) if isinstance(block, list)
    )
    assert promoted[-1]["role"] == "user"
    assert promoted[-1]["content"][-1] == image
    assert "image metadata" in promoted[-1]["content"][0]["text"]
