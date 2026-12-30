"""One look at the account, then the files of the site: python3 poll.py <folder>. poll.yml runs it every 30 minutes.

Keys come from the environment: POLYMARKET_KEY_ID, POLYMARKET_SECRET_KEY, SITE_KEY. The log of a public repository is public,
so this prints no market, no amount and no error text of the exchange.
state: what must be kept from one look to the next, encrypted with SITE_KEY. It has a branch of its own"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from datetime import date, timedelta

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import exchange
import fund

STATE, SALT, ROUNDS = "state", b"monkey-business", 300_000
SECONDS = 150  # that a run takes at least


class Stop(Exception):
    """With a text that everybody may read"""


# ---- secrets ----

def code(purpose):
    """16 hex digits nobody can guess, always the same ones for the same purpose"""
    return hmac.new(os.environ["SITE_KEY"].encode(), purpose.encode(), hashlib.sha256).hexdigest()[:16]


def seal(key, value):
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, json.dumps(value).encode(), None)


def unseal(key, raw):
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], None))


def state_key():
    return hashlib.sha256(b"state" + os.environ["SITE_KEY"].encode()).digest()


def page_for(owner_of, value):
    """-> (name, text) of a part of data.json that only who knows the code can find and read"""
    made = hashlib.pbkdf2_hmac("sha256", owner_of.encode(), SALT, ROUNDS, 48)
    return made[:16].hex(), base64.b64encode(seal(made[16:], value)).decode()


# ---- one look ----

def try_often(read):
    for wait in (2, 5, None):
        try:
            return read()
        except Exception:
            if wait is None:
                raise
            time.sleep(wait)


def look(account, now):
    """-> what the activities add up to, $ from selling everything now, $ at middle prices, does the cash fit?"""
    for wait in (20, 20, 0):  # a trade between two requests makes them differ for a moment
        book = exchange.read_book(try_often(account.activities), exchange.day_of(now))
        cash, positions = try_often(account.cash), try_often(account.positions)
        there = {slug: float(p["netPositionDecimal"]) for slug, p in positions.items() if float(p["netPositionDecimal"])}
        fits = abs(book.cash - cash) < .1 and all(abs(book.held.get(s, 0) - there.get(s, 0)) < .01 for s in {*book.held, *there})
        if fits:
            break
        time.sleep(wait)
    sold = middle = book.cash
    for slug, contracts in book.held.items():
        closed_value = exchange.money(positions.get(slug) or {}, "cashValue")
        brings, between = exchange.worth(contracts, try_often(lambda: exchange.offers(slug)), closed_value, now)
        sold, middle = sold + brings, middle + between
        time.sleep(.15)
    return book, sold, middle, fits


def key_of(at, amount):
    return f"{at:.6f} {amount:.2f}"


def remember(state, book, now, worth):
    """New money gets its units, and today its worth"""
    there = {key_of(at, amount) for at, _, amount in book.moves}
    for gone in [m for m in state["moves"] if m["key"] not in there]:  # taken back by the bank: as if it never came
        state["moves"].remove(gone)
        for m in state["moves"]:
            m["worth"] -= gone["amount"] if m["at"] > gone["at"] else 0.
    known = {m["key"] for m in state["moves"]}
    found = [move for move in book.moves if key_of(move[0], move[2]) not in known]
    keys = [key_of(at, amount) for at, _, amount in sorted(found)]
    for key, move in zip(keys, fund.new_moves(found, state["last"], (now, worth))):
        state["moves"].append(vars(move) | {"key": key})
    put_in = sum(m["amount"] for m in state["moves"])
    if abs(put_in - sum(amount for *_, amount in book.moves)) > .005:
        raise Stop("money in and out does not add up with what was counted before")
    deposits, last = fund.register([fund.Move(m["at"], m["kind"], m["amount"], m["worth"]) for m in state["moves"]])
    state["days"][exchange.day_of(now).isoformat()] = [worth, put_in, fund.price_of(worth, deposits, last)]
    state["last"] = [now, worth]
    today, profit = exchange.day_of(now).isoformat(), worth - put_in
    if state.get("rates", [""])[0] != today:  # once a day and not at every look, or everybody could read each trade from them
        state["rates"] = [today, round(profit / book.bought, 3) if book.bought else 0,
                          round(profit / book.nights, 3) if book.nights else 0, round(book.fees, 2)]
    return deposits, put_in


# ---- what the site shows ----

def daily(days):
    """-> [(day, profit)]: money put in is no profit"""
    ends = sorted(days.items())
    made = [(day, worth - last - (put_in - had)) for (_, (last, had, _)), (day, (worth, put_in, _)) in zip(ends, ends[1:])]
    first = next((i for i, (_, profit) in enumerate(made) if abs(profit) > .005), len(made))
    return made[first:]


def since(days, today, back):
    """Profit since the end of the day that many days ago, or since the first day"""
    ends = sorted(days.items())
    before = [end for day, end in ends if (date.fromisoformat(today) - date.fromisoformat(day)).days >= back]
    last, had, _ = before[-1] if before else ends[0][1]
    worth, put_in, _ = days[today]
    return worth - last - (put_in - had)


def shown(state, deposits, put_in, now, worth, middle, fits):
    days, today = state["days"], exchange.day_of(now).isoformat()
    price, (_, per_dollar, per_night, fees) = days[today][2], state["rates"]
    yesterday = (date.fromisoformat(today) - timedelta(1)).isoformat()
    profit, made = worth - put_in, daily(days)
    moves = sorted(state["moves"], key=lambda m: m["at"])
    each = [dict(id=code("deposit " + m["key"]), at=float(m["key"].split()[0]), bonus="BONUS" in d.kind,
                 amount=d.amount, units=d.units, price=d.price, now=price, worth=d.units * price, out=d.out,
                 profit=d.units * price + d.out - d.amount, share=d.units * price / worth if worth else 0)
            for d, m in zip(deposits, [m for m in moves if m["amount"] > 0])]
    if abs(sum(d["worth"] for d in each) - worth) > .005 or abs(sum(d["profit"] for d in each) - profit) > .005:
        raise Stop("the deposits do not add up to the account")
    sealed = dict([page_for(code("owner"), {"deposits": each}), *(page_for(d["id"], {"deposit": d}) for d in each)])
    return dict(
        updated=int(now), worth=round(worth, 2), middle=round(middle, 2), put_in=put_in, came=sum(d.amount for d in deposits),
        profit=round(profit, 2), growth=round(price - 1, 3), fits=fits,
        today=round(since(days, today, 1), 2) if yesterday in days else None, week=round(since(days, today, 7), 2),
        per_dollar=per_dollar, per_night=per_night, fees=fees,
        up=sum(v > .005 for _, v in made), of=len(made), fall=fund.fall(p for _, (*_, p) in sorted(days.items())),
        best=max(made, key=lambda d: d[1], default=None), worst=min(made, key=lambda d: d[1], default=None),
        estimated=state["estimated"], days=[[day, round(v, 2), had] for day, (v, had, _) in sorted(days.items())],
        sealed=dict(sorted(sealed.items())))


def rounded(x):
    if isinstance(x, float):
        return round(x, 5)
    return {k: rounded(v) for k, v in x.items()} if isinstance(x, dict) else [rounded(v) for v in x] if isinstance(x, (list, tuple)) else x


def main(folder):
    if not os.path.exists(STATE):
        raise Stop("no state yet: setup.sh makes it")
    with open(STATE, "rb") as file:
        state = unseal(state_key(), file.read())
    account, now = exchange.Account(os.environ["POLYMARKET_KEY_ID"], os.environ["POLYMARKET_SECRET_KEY"]), time.time()
    book, worth, middle, fits = look(account, now)
    deposits, put_in = remember(state, book, now, worth)
    data = rounded(shown(state, deposits, put_in, now, worth, middle, fits))
    with open(f"{folder}/data.json", "w") as file:
        json.dump(data, file)
    with open(STATE, "wb") as file:
        file.write(seal(state_key(), state))
    time.sleep(max(0., now + SECONDS - time.time()))  # the log shows how long this took, and that would tell how many bets there are
    print("done")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Stop as e:
        sys.exit(f"stopped: {e}")
    except Exception as e:  # its text could name a market
        sys.exit(f"failed: {type(e).__name__} {getattr(e, 'code', '')}")
