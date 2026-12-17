import pytest
from pydantic import SecretStr

from shop.config import settings
from shop.db import Store
from shop.deposits import balance, create, reconcile
from shop.models import User
from shop.seed import seed
from shop.xrocket import GatewayError, api, parse_amount, verify


@pytest.fixture
def invoice(monkeypatch):
    monkeypatch.setattr(settings, "xrocket_token", SecretStr("fake"))
    store = Store()
    seed(store)
    buyer = store.add(User, id=77, name="test")
    item = create(store, buyer, 1234)
    data = dict(
        id="id1",
        clientInvoiceId=item.reference,
        priceCurrency="USDT",
        priceAmount="12.3400",
        status="paid",
    )
    return store, buyer, item, data


def test_payment_once(invoice, monkeypatch):
    store, buyer, item, data = invoice
    reconcile(item, verify({**data, "status": "partially_paid"}, item))
    assert balance(store, buyer) == 0
    reconcile(item, verify(data, item))
    reconcile(item, verify(data, item))
    assert balance(store, buyer) == 1234 and buyer.total == 1250
    assert item.paid_at is not None
    monkeypatch.setattr(settings, "xrocket_testnet", True)
    assert balance(store, buyer) == 0


@pytest.mark.parametrize(
    "bad",
    [
        dict(priceCurrency="BTC"),
        dict(priceAmount="12.33"),
        dict(priceAmount="NaN"),
        dict(clientInvoiceId="another"),
        dict(id="other"),
        dict(status="ok"),
        dict(status="active", links={"telegramBotLink": "https://example.com/ref"}),
    ],
)
def test_untrusted_result(invoice, bad):
    store, buyer, item, data = invoice
    item.provider_id = "id1"
    with pytest.raises(GatewayError):
        verify({**data, **bad}, item)
    assert balance(store, buyer) == 0


@pytest.mark.asyncio
async def test_create_and_cancel(invoice, monkeypatch):
    store, buyer, item, data = invoice
    calls = []

    async def request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        if method == "POST":
            return {
                **data,
                "status": "active",
                "links": {"telegramBotLink": "https://t.me/xRocket?start=inv_demo"},
            }
        if method == "GET":
            return {**data, "status": "cancelled"}

    monkeypatch.setattr(api, "request", request)
    reconcile(item, await api.sync(item, "create"))
    assert item.link.endswith("inv_demo")
    reconcile(item, await api.sync(item, "cancel"))
    assert [x[:2] for x in calls] == [
        ("POST", "/invoices"),
        ("DELETE", "/invoice"),
        ("GET", "/invoice"),
    ]
    request = calls[0][2]["json"]
    assert (
        request["priceAmount"] == "12.34"
        and request["priceCurrency"] == "USDT"
        and request["expiresIn"] == 900000
    )
    assert calls[-1][2]["params"] == {"clientInvoiceId": item.reference}
    assert item.status == "cancelled" and balance(store, buyer) == 0


def test_usdt_limits():
    assert parse_amount("1,12") == 112
    for value in ("0", "0.99", "-1", "1.001", "1e3", "1 0000", "1000.01"):
        with pytest.raises(ValueError):
            parse_amount(value)
