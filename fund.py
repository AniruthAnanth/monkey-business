"""The accounting, the way a fund does it.

Money that comes in buys units at the price of a unit at that moment. Money that goes out gives units back at the price of
that moment. So new money never changes what older money made, and all deposits together are always the whole account.
A unit costs $1 on the first day. Its price is the account's worth divided by the units: what everything would bring if it
was sold right now to the buyers in the order books, after fees."""
from dataclasses import dataclass


@dataclass
class Move:
    """Money in, or out if the amount is below zero. worth: of the whole account just before it"""
    at: float
    kind: str
    amount: float
    worth: float


@dataclass
class Deposit:
    at: float
    kind: str
    amount: float
    price: float  # of a unit when it came in
    units: float
    out: float = 0.  # $ that were already paid out of it


def register(moves):
    """-> the deposits, with the units each one has now. Money out is taken from all of them in proportion"""
    deposits = []
    for move in sorted(moves, key=lambda m: m.at):
        units = sum(d.units for d in deposits)
        if move.worth <= 0:  # nothing was left: the old units are worth nothing for ever
            for d in deposits:
                d.units = 0.
            units = 0.
        price = move.worth / units if units > 0 else 1.
        if move.amount > 0:
            deposits.append(Deposit(move.at, move.kind, move.amount, price, move.amount / price))
        elif units > 0:
            gone = min(1., -move.amount / move.worth)
            for d in deposits:
                d.out += d.units * gone * price
                d.units *= 1 - gone
    return deposits


def price_of(worth, deposits):
    units = sum(d.units for d in deposits)
    return worth / units if units > 0 else 1.


def between(at, before, after):
    """The worth at a moment between two looks (time, worth), on the straight line from one to the other"""
    (t0, v0), (t1, v1) = before, after
    part = min(1., max(0., (at - t0) / (t1 - t0))) if t1 > t0 else 1.
    return v0 + part * (v1 - v0)


def new_moves(found, before, after):
    """found: [(time, kind, amount)] that came since the look before. after: the look now, with that money in it.
    What the account was worth just before each one. Money that was sent earlier but arrived only now counts from now on,
    so it never changes the units of what came in before"""
    now, worth = after
    market = now, worth - sum(amount for *_, amount in found)  # as if no money had moved
    moves, earlier = [], 0.
    for sent, kind, amount in sorted(found):
        at = min(now, max(before[0], sent))
        moves.append(Move(at, kind, amount, between(at, before, market) + earlier))
        earlier += amount
    return moves


def fall(prices):
    """The deepest fall of a unit from its highest price before, as a share"""
    top = worst = 0.
    for price in prices:
        top = max(top, price)
        worst = min(worst, price / top - 1)
    return worst
