"""One look at the account, then the files of the site: python3 poll.py <folder>. poll.yml runs it every 5 minutes.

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

STATE, ROUNDS = "state", 300_000
BLOCK, PARTS = 4096, 16  # everything encrypted has the same length and number, or that would tell how many deposits there are
SECONDS = 60  # that a run takes at least


class Stop(Exception):
    """With a text that everybody may read"""


# ---- secrets ----

def code(purpose):
    """16 hex digits nobody can guess, always the same ones for the same purpose"""
    return hmac.new(os.environ["SITE_KEY"].encode(), purpose.encode(), hashlib.sha256).hexdigest()[:16]


def seal(key, value):
    nonce, text = secrets.token_bytes(12), json.dumps(value).encode()
    return nonce + AESGCM(key).encrypt(nonce, text.ljust(-(-len(text) // BLOCK) * BLOCK), None)


def unseal(key, raw):
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], None))


def state_key():
    return hashlib.sha256(b"state" + os.environ["SITE_KEY"].encode()).digest()


def page_for(owner_of, value, salt):
    """-> (name, text) of a part of data.json that only who knows the code can find and read"""
    made = hashlib.pbkdf2_hmac("sha256", owner_of.encode(), salt.encode(), ROUNDS, 48)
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
    """-> what the activities add up to, $ from selling everything now, $ at middle prices, does the cash fit?,
    how far the profit was below and above that in the last half hour"""
    for wait in (20, 20, 0):  # a trade between two requests makes them differ for a moment
        activities = try_often(account.activities)
        book = exchange.read_book(activities, exchange.day_of(now))
        cash, positions = try_often(account.cash), try_often(account.positions)
        there = {slug: float(p["netPositionDecimal"]) for slug, p in positions.items() if float(p["netPositionDecimal"])}
        fits = abs(book.cash - cash) < .1 and all(abs(book.held.get(s, 0) - there.get(s, 0)) < .01 for s in {*book.held, *there})
        if fits:
            break
        time.sleep(wait)
    middle, each = book.cash, {}
    for slug, contracts in book.held.items():
        closed_value = exchange.money(positions.get(slug) or {}, "cashValue")
        each[slug], between = exchange.worth(contracts, try_often(lambda: exchange.offers(slug)), closed_value, now)
        middle += between
        time.sleep(.15)
    try:
        swing = exchange.swing(activities, book, each, now)
    except Exception:
        swing = 0., 0.  # without the past prices the page shows one number
    return book, book.cash + sum(each.values()), middle, fits, swing


def key_of(at, amount):
    return f"{at:.6f} {amount:.2f}"


def remember(state, book, now, worth):
    """New money gets its units, and today its worth"""
    there = {key_of(at, amount) for at, _, amount in book.moves}
    for gone in [m for m in state["moves"] if m["key"] not in there]:  # taken back by the bank: as if it never came
        i = state["moves"].index(gone)
        del state["moves"][i]
        for m in state["moves"][i:]:  # they are in the order in which they came
            m["worth"] -= gone["amount"]
        state["last"][1] -= gone["amount"]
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


def shown(state, deposits, put_in, now, worth, middle, fits, swing):
    """What everybody may see, and in "sealed" the rest: for who has the code of a deposit, or of the owner"""
    days, today = state["days"], exchange.day_of(now).isoformat()
    price, (_, per_dollar, per_night, fees) = days[today][2], state["rates"]
    came = sum(d.amount for d in deposits)
    yesterday = (date.fromisoformat(today) - timedelta(1)).isoformat()
    profit, made = worth - put_in, daily(days)
    moves = sorted(state["moves"], key=lambda m: m["at"])
    each = [dict(id=code("deposit " + m["key"]), at=float(m["key"].split()[0]), bonus="BONUS" in d.kind,
                 amount=d.amount, units=d.units, price=d.price, now=price, worth=d.units * price, out=d.out,
                 profit=d.units * price + d.out - d.amount, share=d.units * price / worth if worth else 0,
                 swing=[d.units * price * s / worth if worth else 0 for s in swing])
            for d, m in zip(deposits, [m for m in moves if m["amount"] > 0])]
    if any(d.units for d in deposits) and (abs(sum(d["worth"] for d in each) - worth) > .005 or abs(sum(d["profit"] for d in each) - profit) > .005):
        raise Stop("the deposits do not add up to the account")
    whole = dict(
        worth=worth, middle=middle, put_in=put_in, came=came, profit=profit, growth=price - 1, swing=swing,
        today=since(days, today, 1) if yesterday in days else None, week=since(days, today, 7),
        per_dollar=per_dollar, per_night=per_night, fees=fees,
        up=sum(v > .005 for _, v in made), of=len(made), fall=fund.fall(p for _, (*_, p) in sorted(days.items())),
        best=max(made, key=lambda d: d[1], default=None), worst=min(made, key=lambda d: d[1], default=None),
        estimated=state["estimated"], days=[[day, *end] for day, end in sorted(days.items())])
    if os.environ.get("SHADOW_SUMMARY"):
        whole["shadow"] = json.loads(os.environ["SHADOW_SUMMARY"])
    salt = secrets.token_hex(8)  # so the parts have new names at every look
    sealed = dict(page_for(name, rounded(value), salt) for name, value in [
        (code("owner"), {"whole": whole, "deposits": each}), *((d["id"], {"deposit": d}) for d in each)])
    while len(sealed) < PARTS:
        sealed[secrets.token_hex(16)] = base64.b64encode(secrets.token_bytes(12 + BLOCK + 16)).decode()
    return dict(salt=salt, updated=int(now), fits=fits, per_dollar=per_dollar, sealed=dict(sorted(sealed.items())),
                percent=[round((profit + s) / came, 3) if came else 0 for s in swing])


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
    book, worth, middle, fits, swing = look(account, now)
    then, profit = state["last"][0], state["last"][1] - sum(m["amount"] for m in state["moves"])
    deposits, put_in = remember(state, book, now, worth)
    if now - then < 1.4 * exchange.WINDOW:  # the look before belongs to the range too
        change = profit - (worth - put_in)
        swing = min(swing[0], change), max(swing[1], change)
    data = shown(state, deposits, put_in, now, worth, middle, fits, swing)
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
