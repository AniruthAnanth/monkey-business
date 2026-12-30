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
    """-> the deposits, with the units each one has now, and the last price of a unit. Money out is taken from all in proportion"""
    deposits, price = [], 1.
    for move in sorted(moves, key=lambda m: m.at):
        units = sum(d.units for d in deposits)
        if units > 0 and move.worth < .005:  # everything was lost: the old units are worth nothing for ever
            for d in deposits:
                d.units = 0.
            units, price = 0., 1.
        elif units > 0:
            price = move.worth / units
        if move.amount > 0:
            deposits.append(Deposit(move.at, move.kind, move.amount, price, move.amount / price))
        elif units > 0:
            gone = 1. if move.worth + move.amount < .005 else -move.amount / move.worth
            for d in deposits:
                d.out += d.units * gone * price
                d.units *= 1 - gone
    return deposits, price


def price_of(worth, deposits, last=1.):
    """last: the price that stays when all the money was taken out"""
    units = sum(d.units for d in deposits)
    return worth / units if units > 0 else last


def new_moves(found, before, after):
    """found: [(time, kind, amount)] that came since the look before. before, after: (time, worth) of that look and of this one.
    -> what the account was worth just before each one. New money buys at the last price from before it came, so that what it
    costs to bet it is shared by all. Money out goes at the price of now. Money that was sent earlier counts from the look before"""
    (then, level), (now, worth) = before, after
    moves, left = [], sum(amount for *_, amount in found)
    for sent, kind, amount in sorted(found):
        if amount < 0:
            level = max(-amount, worth - left)  # what is there now was there after it
        moves.append(Move(min(now, max(then, sent)), kind, amount, level))
        level, left = level + amount, left - amount
    return moves


def fall(prices):
    """The deepest fall of a unit from its highest price before, as a share"""
    top = worst = 0.
    for price in prices:
        top = max(top, price)
        worst = min(worst, price / top - 1)
    return worst
