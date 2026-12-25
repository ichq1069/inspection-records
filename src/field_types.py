# -*- coding: utf-8 -*-
"""字段类型注册表：集中维护字段类型顺序、中文标签与能力标记，避免各模块各自硬编码。"""

FIELD_TYPE_DEFS = [
    {"type": "text", "label": "单行文本", "multi": False, "choice": False, "attachment": False, "unit": False},
    {"type": "textarea", "label": "多行文本", "multi": False, "choice": False, "attachment": False, "unit": False},
    {"type": "number", "label": "数字", "multi": False, "choice": False, "attachment": False, "unit": False},
    {"type": "date", "label": "日期", "multi": False, "choice": False, "attachment": False, "unit": False},
    {"type": "select", "label": "下拉单选", "multi": False, "choice": True, "attachment": False, "unit": False},
    {"type": "radio", "label": "单选", "multi": False, "choice": True, "attachment": False, "unit": False},
    {"type": "checkbox", "label": "多选", "multi": True, "choice": True, "attachment": False, "unit": False},
    {"type": "multiselect", "label": "下拉多选（可搜索）", "multi": True, "choice": True, "attachment": False, "unit": False},
    {"type": "unit", "label": "单位信息", "multi": False, "choice": False, "attachment": False, "unit": True},
    {"type": "image", "label": "图片", "multi": True, "choice": False, "attachment": True, "unit": False},
    {"type": "file", "label": "附件", "multi": True, "choice": False, "attachment": True, "unit": False},
]

FIELD_TYPES = [d["type"] for d in FIELD_TYPE_DEFS]
TYPE_LABELS = {d["type"]: d["label"] for d in FIELD_TYPE_DEFS}
CHOICE_TYPES = tuple(d["type"] for d in FIELD_TYPE_DEFS if d["choice"])
MULTI_TYPES = tuple(d["type"] for d in FIELD_TYPE_DEFS if d["multi"])
ATTACHMENT_TYPES = tuple(d["type"] for d in FIELD_TYPE_DEFS if d["attachment"])
UNIT_TYPES = tuple(d["type"] for d in FIELD_TYPE_DEFS if d["unit"])


def type_label(t):
    return TYPE_LABELS.get(t, t or "")


def is_choice(t):
    return t in CHOICE_TYPES


def is_multi(t):
    return t in MULTI_TYPES


def is_attachment(t):
    return t in ATTACHMENT_TYPES


def is_unit(t):
    return t in UNIT_TYPES
