"""Minimal client for the RETIM "Contul meu" portal API (https://cp.retim.ro).

The portal (retim.ro/contul-meu) is a Vue app talking JSON to cp.retim.ro with a cookie
session (axios withCredentials). Endpoints and field names below are the ones the portal's
own frontend uses (all read-only GETs except the login):

  POST /api/auth/login            {email, password} -> {status, errors[], message, passwordResetRequired?}
  GET  /api/user                  -> {status, user, previewCustomer{custAccount, name, addresses[] ...}}
  GET  /api/invoices              -> {data: [invoice], settings{gateway}}
       invoice = {id, number, date "dd.mm.yyyy", dueDate, amount, dueAmount, status, statusName,
                  unpaid, noDetails, settlements[{docNumber, docDate, amount, paymentAmount, ref}],
                  invoiceLines[{name, salesUnit, salesPrice, qty, lineAmountMst, taxAmountMst}]}
  GET  /api/payments              -> {data: [{amount, description, transactionReference, transactionDate}]}
  GET  /api/card-payments         -> {data: [... description = invoice number ...]}
  GET  /api/app/settings          -> {settings{disablePayments, dashboardBanner{active, description}}}
  GET  /invoices/{id}/download    -> the invoice PDF, base64 text

No payment is ever started from here: paying stays a human action in the portal.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, field
from datetime import date, datetime
import logging
import re
from typing import Any

import aiohttp

from .const import API_BASE

_LOGGER = logging.getLogger(__name__)

_HEADERS = {
    "Accept": "application/json",
    "Origin": "https://retim.ro",
    "Referer": "https://retim.ro/",
    "User-Agent": "HomeAssistant-RETIM/0.2 (+https://www.home-assistant.io)",
}
_PERIOD = re.compile(r"Perioada:\s*(\d{2}\.\d{2}\.\d{4})\s*-\s*(\d{2}\.\d{2}\.\d{4})")


class RetimError(Exception):
    """Generic API error (network, unexpected payload)."""


class RetimAuthError(RetimError):
    """Bad credentials or the account needs action in the portal."""


def _to_float(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace("Lei", "").replace("RON", "").strip()
    # "1.234,56" (ro) or "1234.56"
    if "," in text and text.rfind(",") > text.rfind("."):
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return 0.0


_DATE_FORMATS = ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")


def _to_date(value: Any) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def _to_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "da")
    return bool(value)


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


@dataclass
class InvoiceLine:
    name: str
    unit: str
    price: float
    qty: float
    net: float
    vat: float
    period_start: date | None
    period_end: date | None

    @property
    def is_adjustment(self) -> bool:
        return self.name.lower().startswith("diferenta")

    def as_dict(self) -> dict[str, Any]:
        return {
            "description": self.name.split("\n", 1)[0].strip(),
            "period_start": _iso(self.period_start),
            "period_end": _iso(self.period_end),
            "unit": self.unit,
            "unit_price": self.price,
            "qty": self.qty,
            "net": round(self.net, 2),
            "vat": round(self.vat, 2),
            "total": round(self.net + self.vat, 2),
        }


@dataclass
class Settlement:
    """A payment matched against one invoice."""

    method: str
    date: date | None
    amount: float
    reference: str

    def as_dict(self) -> dict[str, Any]:
        return {"method": self.method, "date": _iso(self.date), "amount": self.amount, "reference": self.reference}


@dataclass
class Invoice:
    """One invoice as shown in the portal."""

    id: Any
    number: str
    issued: date | None
    due: date | None
    amount: float
    due_amount: float
    unpaid: bool
    status: str = ""
    has_pdf: bool = True
    lines: list[InvoiceLine] = field(default_factory=list)
    settlements: list[Settlement] = field(default_factory=list)

    @property
    def to_pay(self) -> float:
        """What the portal itself counts as still to pay."""
        if not self.unpaid:
            return 0.0
        return self.due_amount if self.due_amount > 0 else self.amount

    @property
    def period_start(self) -> date | None:
        starts = [ln.period_start for ln in self.lines if ln.period_start]
        return min(starts) if starts else None

    @property
    def period_end(self) -> date | None:
        ends = [ln.period_end for ln in self.lines if ln.period_end]
        return max(ends) if ends else None

    @property
    def persons(self) -> float | None:
        qty = [ln.qty for ln in self.lines if not ln.is_adjustment and ln.unit.lower().startswith("pers")]
        return max(qty) if qty else None

    @property
    def monthly_price(self) -> float | None:
        """Tariff per person per month (without VAT) of the newest full-month line."""
        full = [ln for ln in self.lines if not ln.is_adjustment and ln.unit.lower().startswith("pers")
                and ln.period_end]
        if not full:
            return None
        return max(full, key=lambda ln: ln.period_end).price

    @property
    def net(self) -> float:
        return round(sum(ln.net for ln in self.lines), 2)

    @property
    def vat(self) -> float:
        return round(sum(ln.vat for ln in self.lines), 2)

    @property
    def paid_on(self) -> date | None:
        dates = [s.date for s in self.settlements if s.date]
        return max(dates) if dates else None

    def as_dict(self, *, lines: bool = False) -> dict[str, Any]:
        out = {
            "number": self.number,
            "date": _iso(self.issued),
            "due_date": _iso(self.due),
            "amount": self.amount,
            "to_pay": round(self.to_pay, 2),
            "unpaid": self.unpaid,
            "status": self.status,
            "period_start": _iso(self.period_start),
            "period_end": _iso(self.period_end),
            "paid_on": _iso(self.paid_on),
        }
        if lines:
            out["persons"] = self.persons
            out["price_per_person_month"] = self.monthly_price
            out["net"] = self.net
            out["vat"] = self.vat
            out["lines"] = [ln.as_dict() for ln in self.lines]
            out["payments"] = [s.as_dict() for s in self.settlements]
        return out


@dataclass
class Payment:
    """One entry of the account's payment history."""

    amount: float
    date: date | None
    method: str
    reference: str
    invoice_number: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"date": _iso(self.date), "amount": self.amount, "method": self.method,
                "reference": self.reference, "invoice": self.invoice_number}


@dataclass
class RetimData:
    """Everything one refresh returns."""

    invoices: list[Invoice] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    customer: dict[str, Any] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)

    @property
    def unpaid(self) -> list[Invoice]:
        return [i for i in self.invoices if i.unpaid]

    @property
    def total_to_pay(self) -> float:
        return round(sum(i.to_pay for i in self.invoices), 2)

    @property
    def next_due(self) -> date | None:
        dues = [i.due for i in self.unpaid if i.due]
        return min(dues) if dues else None

    @property
    def overdue(self) -> bool:
        nd = self.next_due
        return bool(nd and nd < date.today())

    @property
    def sorted_invoices(self) -> list[Invoice]:
        return sorted(self.invoices, key=lambda i: i.issued or date.min, reverse=True)

    @property
    def latest(self) -> Invoice | None:
        inv = self.sorted_invoices
        return inv[0] if inv else None

    @property
    def last_paid_invoice(self) -> Invoice | None:
        paid = [i for i in self.invoices if not i.unpaid]
        if not paid:
            return None
        return max(paid, key=lambda i: (i.paid_on or date.min, i.issued or date.min))

    @property
    def last_payment(self) -> Payment | None:
        dated = [p for p in self.payments if p.date]
        return max(dated, key=lambda p: p.date) if dated else None

    def paid_in_year(self, year: int) -> float:
        return round(sum(p.amount for p in self.payments if p.date and p.date.year == year), 2)

    def invoiced_in_year(self, year: int) -> float:
        return round(sum(i.amount for i in self.invoices if i.issued and i.issued.year == year), 2)

    @property
    def next_invoice_estimate(self) -> date | None:
        """Issue date of the next invoice, from the spacing of the last two (RETIM bills quarterly)."""
        dated = [i.issued for i in self.sorted_invoices if i.issued]
        if not dated:
            return None
        months = 3
        if len(dated) >= 2:
            months = max(1, round((dated[0] - dated[1]).days / 30.4))
        y, m = dated[0].year, dated[0].month + months
        y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
        # RETIM issues on the last day of the month
        first_of_following = date(y + m // 12, m % 12 + 1, 1)
        return date.fromordinal(first_of_following.toordinal() - 1)

    @property
    def banner(self) -> str | None:
        b = (self.settings or {}).get("dashboardBanner") or {}
        return b.get("description") if b.get("active") else None

    @property
    def payments_disabled(self) -> bool:
        return bool((self.settings or {}).get("disablePayments"))


def parse_line(raw: dict[str, Any]) -> InvoiceLine:
    name = str(raw.get("name") or "")
    m = _PERIOD.search(name)
    return InvoiceLine(
        name=name,
        unit=str(raw.get("salesUnit") or ""),
        price=_to_float(raw.get("salesPrice")),
        qty=_to_float(raw.get("qty")),
        net=_to_float(raw.get("lineAmountMst")),
        vat=_to_float(raw.get("taxAmountMst")),
        period_start=_to_date(m.group(1)) if m else None,
        period_end=_to_date(m.group(2)) if m else None,
    )


def parse_invoice(raw: dict[str, Any]) -> Invoice:
    return Invoice(
        id=raw.get("id"),
        number=str(raw.get("number") or raw.get("id") or ""),
        issued=_to_date(raw.get("date")),
        due=_to_date(raw.get("dueDate")),
        amount=_to_float(raw.get("amount")),
        due_amount=_to_float(raw.get("dueAmount")),
        unpaid=_to_bool(raw.get("unpaid")),
        status=str(raw.get("statusName") or ""),
        has_pdf=not _to_bool(raw.get("noDetails")),
        lines=[parse_line(r) for r in raw.get("invoiceLines") or [] if isinstance(r, dict)],
        settlements=[
            Settlement(
                method=str(s.get("docNumber") or ""),
                date=_to_date(s.get("docDate")),
                amount=_to_float(s.get("paymentAmount") or s.get("amount")),
                reference=str(s.get("ref") or ""),
            )
            for s in raw.get("settlements") or [] if isinstance(s, dict)
        ],
    )


def parse_payments(payments: list[dict], card_payments: list[dict]) -> list[Payment]:
    """Account payment history; card payments tell which invoice a payment was for."""
    by_ref = {str(c.get("transactionReference")): str(c.get("description") or "") for c in card_payments
              if isinstance(c, dict)}
    out = []
    for p in payments:
        if not isinstance(p, dict):
            continue
        ref = str(p.get("transactionReference") or "")
        out.append(Payment(
            amount=_to_float(p.get("amount")),
            date=_to_date(p.get("transactionDate")),
            method=str(p.get("description") or ""),
            reference=ref,
            invoice_number=by_ref.get(ref) or None,
        ))
    return out


def _rows(payload: Any) -> list:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    return rows if isinstance(rows, list) else []


class RetimClient:
    """Cookie-session client. One instance per config entry."""

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        # `session` must have its own cookie jar (HA: async_create_clientsession), since
        # the portal keeps the login in cookies.
        self._session = session
        self._email = email
        self._password = password
        self._logged_in = False

    async def login(self) -> None:
        try:
            async with self._session.post(
                f"{API_BASE}/api/auth/login", headers=_HEADERS,
                json={"email": self._email, "password": self._password},
            ) as resp:
                body = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise RetimError(f"login request failed: {err}") from err
        if not isinstance(body, dict):
            raise RetimError("unexpected login response")
        if body.get("passwordResetRequired"):
            raise RetimAuthError(
                "RETIM requires a password reset - log in once at retim.ro/contul-meu and set a new password"
            )
        errors = body.get("errors") or []
        if not body.get("status") or errors:
            message = body.get("message") or (errors[0] if errors else "login refused")
            raise RetimAuthError(str(message))
        self._logged_in = True

    async def _request(self, path: str, *, retry: bool = True, raw: bool = False) -> Any:
        if not self._logged_in:
            await self.login()
        try:
            async with self._session.get(f"{API_BASE}{path}", headers=_HEADERS) as resp:
                if resp.status == 401 and retry:
                    self._logged_in = False
                    return await self._request(path, retry=False, raw=raw)
                if resp.status == 401:
                    raise RetimAuthError("session refused after re-login")
                resp.raise_for_status()
                if raw:
                    return await resp.text()
                return await resp.json(content_type=None)
        except RetimError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise RetimError(f"GET {path} failed: {err}") from err

    async def _optional(self, path: str) -> Any:
        try:
            return await self._request(path)
        except RetimAuthError:
            raise
        except RetimError as err:  # extras must never break the refresh
            _LOGGER.debug("RETIM %s failed: %s", path, err)
            return None

    async def fetch(self) -> RetimData:
        invoices_raw = await self._request("/api/invoices")
        if not isinstance(invoices_raw, (dict, list)) or not isinstance(
            invoices_raw.get("data") if isinstance(invoices_raw, dict) else invoices_raw, list
        ):
            raise RetimError("unexpected /api/invoices payload")
        data = RetimData(invoices=[parse_invoice(r) for r in _rows(invoices_raw) if isinstance(r, dict)])
        user = await self._optional("/api/user")
        if isinstance(user, dict):
            data.customer = user.get("previewCustomer") or {}
        data.payments = parse_payments(
            _rows(await self._optional("/api/payments")), _rows(await self._optional("/api/card-payments"))
        )
        settings = await self._optional("/api/app/settings")
        if isinstance(settings, dict):
            data.settings = settings.get("settings") or {}
        return data

    async def download_invoice(self, invoice_id: Any) -> bytes:
        """The invoice PDF (the portal returns it base64-encoded)."""
        text = await self._request(f"/invoices/{invoice_id}/download", raw=True)
        try:
            pdf = base64.b64decode("".join(str(text).split()), validate=True)
        except (binascii.Error, ValueError) as err:
            raise RetimError("invoice download is not base64") from err
        if not pdf.startswith(b"%PDF"):
            raise RetimError("invoice download is not a PDF")
        return pdf
