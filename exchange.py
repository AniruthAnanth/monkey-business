"""Reads one Polymarket US account and what it would bring. Only GET requests: nothing here can place an order."""
import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HOME = ZoneInfo("America/Chicago")
PAGES = 200  # of 100 activities


def day_of(t) -> date:
    return datetime.fromtimestamp(t, HOME).date()


def unix(text):
    """2026-12-18T03:20:40.835246704Z, with as many digits as there are"""
    whole, _, rest = text.rstrip("Z").partition(".")
    return datetime.fromisoformat(whole + "+00:00").timestamp() + float(f"0.{rest or 0}")


def get(address, headers=None):
    request = urllib.request.Request(address, headers={"User-Agent": "research-client"} | (headers or {}))
    with urllib.request.urlopen(request, timeout=20) as answer:
        return json.load(answer)


class Account:
    def __init__(self, key_id, secret):
        self.id, self.key = key_id, Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret)[:32])

    def get(self, path, query=""):
        now = str(int(time.time() * 1000))
        signature = base64.b64encode(self.key.sign(f"{now}GET{path}".encode())).decode()
        return get("https://api.polymarket.us" + path + query, {
            "X-PM-Access-Key": self.id, "X-PM-Timestamp": now, "X-PM-Signature": signature})

    def pages(self, path):
        cursor = ""
        for _ in range(PAGES):
            page = self.get(path, "?limit=100" + (cursor and f"&cursor={urllib.parse.quote(cursor, '')}"))
            yield page
            cursor = page.get("nextCursor") or ""
            if page.get("eof") or not cursor:
                return
        raise RuntimeError("more pages than expected")

    def activities(self):
        return [a for page in self.pages("/v1/portfolio/activities") for a in page.get("activities") or []]

    def positions(self):
        return {slug: p for page in self.pages("/v1/portfolio/positions") for slug, p in (page.get("positions") or {}).items()}

    def cash(self):
        return float(self.get("/v1/account/balances")["balances"][0]["buyingPower"])


# ---- what the activities add up to ----

@dataclass
class Book:
    """Everything here comes from the list of activities alone, so that cash and bets always fit together"""
    cash: float = 0.
    bought: float = 0.  # $ paid for all bets ever, with fees
    fees: float = 0.
    held: dict = field(default_factory=lambda: defaultdict(float))  # market -> contracts, NO below zero
    cost: dict = field(default_factory=lambda: defaultdict(float))  # of what is held
    flow: dict = field(default_factory=lambda: defaultdict(float))  # $ that the trades of a market brought, before fees
    moves: list = field(default_factory=list)  # (time, kind, $) in and out
    nights: float = 0.  # $ in bets at midnight, added up over all nights


def money(x, name):
    return float((x.get(name) or {}).get("value") or 0)


def time_of(activity):
    if activity.get("positionResolution"):
        return activity["positionResolution"].get("updateTime")
    return (activity.get("trade") or activity.get("accountBalanceChange") or {}).get("createTime")


def add_trade(book, trade):
    mine = trade["aggressor"] if trade.get("isAggressor") else trade["passive"]
    slug, buy, yes = trade["marketSlug"], mine["action"] == "ORDER_ACTION_BUY", mine["outcomeSide"].endswith("_YES")
    contracts, paid, price = float(trade["qtyDecimal"]), money(trade, "cost"), money(trade, "price")  # paid: with the fee
    before_fee, sign = contracts * (price if yes else 1 - price), -1 if buy else 1
    had = book.held[slug]
    book.fees += (before_fee - paid) * sign
    book.cash += paid * sign
    book.flow[slug] += before_fee * sign
    book.held[slug] += contracts if buy == yes else -contracts
    if buy:
        book.bought += paid
        book.cost[slug] += paid
    else:
        book.cost[slug] *= 1 - min(1., contracts / abs(had)) if had else 0.


def add_result(book, result):
    """The exchange gives the profit before fees. A contract pays $1 or nothing, or a part of it after a tied game"""
    slug = result["marketSlug"]
    most = abs(book.held.pop(slug, 0.))
    paid = money(result.get("afterPosition") or {}, "realized") - book.flow.pop(slug, 0.)
    book.cash += next((sure for sure in (0., most) if abs(paid - sure) < .05 * most), min(most, max(0., paid)))
    book.cost.pop(slug, None)


def add_change(book, at, kind, change):
    status = str(change.get("status"))
    amount = float((change.get("metadata") or {}).get("net_amount") or money(change, "amount"))  # after the fee of a card
    early = sum(money(part, "advancedAmount") for part in change.get("transactions") or [])  # can be bet before it has cleared
    if not status.endswith(("COMPLETED", "PARTIALLY_REFUNDED")) and not (status.endswith("PENDING") and 0 < amount <= early):
        return
    amount = -abs(amount) if "WITHDRAWAL" in kind else amount
    book.cash += amount
    if not re.search("REBATE|LIQUIDITY|REWARD", kind):  # those are earned
        book.moves.append((at, kind.removeprefix("ACTIVITY_TYPE_"), amount))


def read_book(activities, today):
    book, night = Book(), None
    for activity in sorted((a for a in activities if time_of(a)), key=time_of):
        at, kind = unix(time_of(activity)), activity.get("type", "")
        night = night or day_of(at)
        while night < day_of(at):
            book.nights += sum(book.cost.values())
            night += timedelta(1)
        if kind == "ACTIVITY_TYPE_TRADE":
            add_trade(book, activity["trade"])
        elif kind == "ACTIVITY_TYPE_POSITION_RESOLUTION":
            add_result(book, activity["positionResolution"])
        elif activity.get("accountBalanceChange"):
            add_change(book, at, kind, activity["accountBalanceChange"])
    while night and night < today:
        book.nights += sum(book.cost.values())
        night += timedelta(1)
    book.held = {slug: n for slug, n in book.held.items() if abs(n) > 1e-6}
    book.cash = round(book.cash, 6)
    return book


# ---- what the bets would bring ----

def fee_rate(now):
    """Of price * (1 - price). It may go up in 2027: until that is known the higher one counts"""
    return .0695 if now < 1798761600 else .11


def offers(slug):
    """-> buyers and sellers of YES as (price, contracts), best first. None: the market is not open"""
    try:
        market = get(f"https://gateway.polymarket.us/v1/markets/{slug}/book?_={time.time():.3f}")["marketData"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return None
    if market.get("state") != "MARKET_STATE_OPEN":
        return None
    def side(name):
        return [(float(x["px"]["value"]), float(x["qty"])) for x in market.get(name) or []]
    return sorted(side("bids"), reverse=True), sorted(side("offers"))


def worth(contracts, book, closed_value, now):
    """-> $ from selling all of it now, and $ at the middle of buyer and seller"""
    held = abs(contracts)
    if not book or not (book[0] or book[1]):
        return closed_value, closed_value  # waits for its result: the exchange's own number
    buyers, sellers = book if contracts > 0 else ([(1 - p, n) for p, n in book[1]], [(1 - p, n) for p, n in book[0]])
    left, brings, fee = held, 0., 0.
    for price, n in buyers:
        sold = min(left, n)
        left -= sold
        brings += sold * price
        fee += fee_rate(now) * sold * price * (1 - price)
    best = buyers[0][0] if buyers else 0.
    near = sellers and sellers[0][0] - best < .2
    return brings - round(fee, 2), held * ((best + sellers[0][0]) / 2 if near else best)


# ---- how that moved in the last half hour ----

WINDOW = 1800


def buyers_by_minute(slug, now):
    """-> {minute: (the best buyer's price of YES, of NO)}, from the public price history"""
    answer = get(f"https://gateway.polymarket.us/v1/price-history?symbol={slug}&timestamp.startTimestamp={int(now) - WINDOW - 300}"
                 f"&timestamp.endTimestamp={int(now)}&fidelity=1")
    return {p["timestamp"]: (1 - p["shortPrice"], 1 - p["longPrice"]) for p in answer.get("history") or []
            if p.get("shortPrice") is not None and p.get("longPrice") is not None}


def swing(activities, book, brings, now, pause=.15):
    """-> how far the profit was below and above the one of now, $. brings: market -> $ from selling it now.
    A contract was worth what it brings now, changed by as much as the best buyer's price was different then"""
    start, times = now - WINDOW, sorted((unix(time_of(a)), i) for i, a in enumerate(activities) if time_of(a))
    minutes, books = range(int(start // 60 + 1) * 60, int(now), 60), {}
    for t in minutes:
        so_far = [activities[i] for at, i in times if at <= t]
        if len(so_far) not in books:
            books[len(so_far)] = read_book(so_far, day_of(t))
        books[t] = books[len(so_far)]
    past = {}
    for slug in {slug for t in minutes for slug in books[t].held}:
        past[slug] = sorted(buyers_by_minute(slug, now).items())
        time.sleep(pause)

    def value(slug, contracts, t):
        side = contracts < 0
        then = next((prices[side] for minute, prices in reversed(past[slug]) if minute <= t), None)
        if slug not in book.held:
            return None if then is None else abs(contracts) * (then - fee_rate(now) * then * (1 - then))
        each = brings[slug] / abs(book.held[slug])
        return abs(contracts) * (each if then is None else min(1., max(0., each + then - past[slug][-1][1][side])))

    def profit(b):
        return b.cash - sum(amount for *_, amount in b.moves)

    was = [0.]
    for t in minutes:
        values = [value(slug, contracts, t) for slug, contracts in books[t].held.items()]
        if None not in values:
            was.append(profit(books[t]) + sum(values) - profit(book) - sum(brings.values()))
    return min(was), max(was)
