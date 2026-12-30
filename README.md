# Monkey Business

One small trading account on Polymarket US, read every 30 minutes and shown on a plain page.

- `exchange.py` reads the account and the order books. Only GET requests.
- `fund.py` is the accounting: money in buys units, money out gives units back, as in a fund.
- `poll.py` makes `site/data.json`. The details of a single deposit are encrypted with its ID,
  but the graph shows how much money came in on which day.
- `.github/workflows/poll.yml` runs it. What must be kept between two runs is encrypted on the branch `state`.
- `setup.sh` is run once by the owner.
