"""The fixed set of things the chat model may ask for (DEVELOPER_PLAN §7.4, ADR-0039).

Tools never accept a price from the model. Handlers live in `quote.py`.
"""

TOOL_NAMES: frozenset[str] = frozenset(
    {
        "find_parts",
        "find_past_jobs",
        "set_job",
        "add_lines",
        "change_line",
        "set_section",
        "set_price",
        "set_hours",
        "set_rate",
        "set_card_payment",
        "set_budget",
        "copy_quote",
        "leave_out",
        "look_up",
        "look_in_manuals",
        "save_job_list",
        "use_job_list",
        "forget_job_list",
        "show_quote",
        "accept",
    }
)
