"""DeepSeek Usage Widget — minimal floating desktop monitor.

Shows: balance, token usage (today/week/month), hourly chart.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from widget import DeepSeekWidget


def main():
    app = DeepSeekWidget()
    app.mainloop()


if __name__ == "__main__":
    main()
