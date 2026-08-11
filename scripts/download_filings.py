"""
Downloads SEC EDGAR filings (10-K + 10-Q) for the 4 target companies:
AAPL, JPM, TSLA, JNJ.

Usage:
    pip install sec-edgar-downloader
    python3 scripts/download_filings.py

Files land in ./sec-edgar-filings/<TICKER>/10-K/... and .../10-Q/...
(relative to wherever you run this from). Safe to re-run - it skips filings
you already have and just adds the missing clean .htm primary document
next to the existing full-submission.txt.
"""

from sec_edgar_downloader import Downloader

# EDGAR requires a real identifying name + email in the user-agent - this is enforced.
YOUR_NAME = "ZainAmjad"
YOUR_EMAIL = "zainamjad590@gmail.com"

COMPANIES = ["AAPL", "JPM", "TSLA", "JNJ"]

def main():
    dl = Downloader(YOUR_NAME, YOUR_EMAIL)

    for ticker in COMPANIES:
        # download_details=True also saves the primary document as a clean,
        # standalone .htm file (no SGML wrapper, no inline-XBRL noise) - this
        # is what the ingestion pipeline should actually parse, not
        # full-submission.txt.
        print(f"Downloading 10-K for {ticker}...")
        dl.get("10-K", ticker, limit=1, download_details=True)

        print(f"Downloading 10-Q for {ticker}...")
        dl.get("10-Q", ticker, limit=1, download_details=True)

    print("\nDone. Filings saved under ./sec-edgar-filings/<TICKER>/10-K and .../10-Q")
    print("\nInvestor decks (PDF, chart-heavy) are NOT on EDGAR - grab these manually:")
    print("  Apple:     investor.apple.com      -> Financial Information -> Quarterly earnings materials")
    print("  JPMorgan:  jpmorganchase.com/ir     -> Quarterly earnings presentation")
    print("  Tesla:     ir.tesla.com             -> Quarterly update deck")
    print("  J&J:       investor.jnj.com         -> Quarterly earnings presentation")

if __name__ == "__main__":
    main()
