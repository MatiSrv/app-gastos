from datetime import date

import anthropic

from app.config import ANTHROPIC_API_KEY

MODEL = "claude-haiku-4-5-20251001"

_PARSE_TOOL = {
    "name": "record_transaction",
    "description": "Extrae la transacción estructurada a partir del mensaje del usuario.",
    "input_schema": {
        "type": "object",
        "properties": {
            "type": {
                "type": "string",
                "enum": ["expense", "income"],
                "description": "'income' solo si el mensaje indica claramente un ingreso; si no, 'expense'.",
            },
            "amount": {
                "type": "string",
                "description": "Monto tal como lo escribió el usuario (se permite 'k', '.' de miles y ',' decimal).",
            },
            "description": {
                "type": "string",
                "description": "Descripción corta del movimiento.",
            },
            "category_name": {
                "type": "string",
                "description": "Un nombre EXACTO de la lista de categorías del usuario. Omitir si no hay match claro.",
            },
            "account_name": {
                "type": "string",
                "description": "Un nombre EXACTO de la lista de cuentas del usuario. Omitir si el usuario no la menciona.",
            },
            "date": {
                "type": "string",
                "description": "Fecha resuelta en formato YYYY-MM-DD relativa a hoy. Omitir si el mensaje no menciona fecha.",
            },
        },
        "required": ["type", "amount", "description"],
    },
}


def parse_message(text: str, categories: list, accounts: list, today: date) -> dict:
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    cat_lines = "\n".join(f"- {c['name']} ({c['type']})" for c in categories) or "(sin categorías)"
    acc_lines = "\n".join(f"- {a['name']}" for a in accounts) or "(sin cuentas)"

    system = (
        "Interpretás mensajes en español rioplatense que describen un gasto o un ingreso "
        "y devolvés la transacción estructurada llamando a la tool.\n"
        f"Hoy es {today.isoformat()} (zona America/Argentina/Buenos_Aires).\n\n"
        f"Categorías del usuario:\n{cat_lines}\n\n"
        f"Cuentas del usuario:\n{acc_lines}\n\n"
        "Reglas:\n"
        "- 'type' es 'expense' salvo que el mensaje sea claramente un ingreso (cobré, me pagaron, sueldo...).\n"
        "- 'category_name' y 'account_name' deben coincidir EXACTAMENTE con un nombre de las listas; si dudás, omitilos.\n"
        "- 'date' solo si el mensaje menciona una fecha (ayer, el 3, etc.), siempre relativa a hoy y nunca futura.\n"
    )

    resp = client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=system,
        tools=[_PARSE_TOOL],
        tool_choice={"type": "tool", "name": "record_transaction"},
        messages=[{"role": "user", "content": text}],
    )

    for block in resp.content:
        if block.type == "tool_use":
            return dict(block.input)

    raise RuntimeError("Claude no devolvió una transacción estructurada")
