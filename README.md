# RETIM (salubrizare Timiș / Arad) for Home Assistant

Reads your invoices from RETIM's **Contul meu** portal and shows what you owe.
It **never pays**: every entity carries a `pay_url` that opens the portal's invoice page,
where you tick the invoice and pay by card yourself.

## Entities
| Entity | Meaning |
|---|---|
| `sensor.retim_amount_to_pay` | Sum still to pay (RON), with the unpaid invoices as attributes |
| `sensor.retim_next_due_date` | Earliest due date of an unpaid invoice |
| `sensor.retim_unpaid_invoices` | How many invoices are unpaid |
| `sensor.retim_latest_invoice` | Latest invoice (number, date, due date, amount) |
| `binary_sensor.retim_payment_due` | On while something is unpaid; attribute `overdue` |

## Install
**Settings → Marketplace → Add from link** → paste `https://github.com/mbaciu/ha-retim` → install → restart
Home Assistant. (Before Home Assistant 2026.12: HACS → ⋮ → Custom repositories, type *Integration*.) Then
Settings → Devices & services → Add integration → **RETIM** → your Contul meu e-mail and password.

If RETIM asks for a password reset (they forced one after 29.10.2026), log in once at
retim.ro/contul-meu, set the new password, then re-authenticate the integration.

## How it works
Uses the same JSON API the portal itself uses (`https://cp.retim.ro/api/...`), with a cookie
session, polling every 6 hours. Not affiliated with RETIM.

## Dashboard
Ready-made cards (an agenda of due dates and one utility card per provider) are in
[mbaciu/ha-bills-cards](https://github.com/mbaciu/ha-bills-cards).
