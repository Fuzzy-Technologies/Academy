"""Local simulator and Robokassa test-only merchant protocol."""

import hashlib
import hmac
import os
import re
import secrets
from dataclasses import dataclass, field
from decimal import Decimal

ORDER_STATES = ("pending", "paid", "failed", "revoked")


def Digest(value):
    """Use a one-way digest of a high-entropy token or merchant string."""

    return hashlib.sha256(value.encode()).hexdigest()


class Refused(Exception):
    """An expected request rejection with no sensitive message."""


@dataclass(frozen=True)
class Merchant:
    """Sign checkout with password one and verify ResultURL with password two."""

    login: str = "local"
    first: str = field(default_factory=lambda: secrets.token_hex(32), repr=False)
    second: str = field(default_factory=lambda: secrets.token_hex(32), repr=False)
    local: bool = True

    @classmethod
    def Test(cls):
        """Require separate test credentials. There is no live mode."""

        login, first, second = (os.environ["ROBO_TEST_" + k] for k in ("LOGIN", "FIRST", "SECOND"))

        if not all((login, first, second)) or first == second:
            raise ValueError("Invalid test configuration")

        return cls(login, first, second, False)

    def Checkout(self, order):
        """Return a browser POST form and never send either merchant secret."""

        if self.local:
            return {"simulator": True}

        amount, invoice = order["amount"], order["id"]

        return {
            "url": "https://auth.robokassa.ru/Merchant/Index.aspx",
            "fields": {
                "MerchantLogin": self.login, "OutSum": amount, "InvId": invoice,
                "Description": "Academy " + order["course"], "IsTest": "1",
                "SignatureValue": Digest(f"{self.login}:{amount}:{invoice}:{self.first}"),
            },
        }

    def Simulate(self, order):
        """Generate a notification only inside the local adapter."""

        if not self.local:
            raise Refused

        amount, invoice = order["amount"], order["id"]

        return dict(InvId=invoice, OutSum=amount, SignatureValue=Digest(f"{amount}:{invoice}:{self.second}"))

    def Confirm(self, tx, form):
        """Verify raw signed fields before comparing amounts or granting rights."""

        amount, invoice, signature = (form.get(k, "") for k in ("OutSum", "InvId", "SignatureValue"))
        names = {key.lower() for key in form}

        if (not re.fullmatch(r"[1-9][0-9]{0,8}", invoice)
                or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})?", amount)
                or not re.fullmatch(r"[0-9a-fA-F]{64}", signature)
                or len(names) != len(form) or ("istest" in names and form.get("IsTest") != "1")
                or names.intersection({"status", "paymentstatus", "state", "paymentstate"})
                or any(name.startswith("shp_") for name in names)):
            raise Refused

        if not hmac.compare_digest(Digest(f"{amount}:{invoice}:{self.second}"), signature.lower()):
            raise Refused

        order = tx.Get("o:" + invoice)

        if (not order or Decimal(order["amount"]) != Decimal(amount)
                or order["id"] != invoice or order["mode"] != self.Mode()):
            raise Refused

        # A browser failure redirect leaves a real order pending. A ledger failure is final.
        if order.get("status") == "pending":
            order["status"] = "paid"
            tx.Put("o:" + invoice, order)

        elif order.get("status") not in ("paid", "revoked"):
            raise Refused

        # Acknowledge verified duplicates without changing a key or reversing a revocation.
        return "OK" + invoice

    def Mode(self):
        """Keep simulated rights separate from merchant test orders."""

        return "local" if self.local else "robokassa-test"
