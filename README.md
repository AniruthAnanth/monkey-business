# Monkey Business

One small trading account on Polymarket US, read every 5 minutes and shown on a plain page. Each look starts the next one; `gh workflow disable poll.yml` stops them.

- `exchange.py` reads the account and the order books. Only GET requests.
- `fund.py` is the accounting: money in buys units, money out gives units back, as in a fund.
- `poll.py` makes `site/data.json`. Everybody can read the profit in percent and per $1 bet. All amounts, the graph and the single
  deposits are encrypted with their codes.
- `.github/workflows/poll.yml` runs it. What must be kept between two runs is encrypted on the branch `state`.
- `setup.sh` is run once by the owner.
