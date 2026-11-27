"""Validation for the spare-label registration payload."""


def label_rows(payload):
    items = payload.get("labels") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= 250:
        raise ValueError("每次须登记 1 到 250 张备用标")
    rows = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"workshop", "code"}:
            raise ValueError("备用标字段为 workshop 和 code")
        workshop = item["workshop"]
        code = item["code"]
        if not isinstance(workshop, str) or not 1 <= len(workshop) <= 32 or not workshop.strip():
            raise ValueError("工作间应为 1 到 32 字的名称")
        if not isinstance(code, str) or not 1 <= len(code) <= 60 or not code.strip():
            raise ValueError("备用标号应有 1 到 60 字并含可见字符")
        if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in workshop + code):
            raise ValueError("工作间和备用标号不可包含控制字符或孤立代理字符")
        rows.append({"workshop": workshop, "code": code})
    return rows
