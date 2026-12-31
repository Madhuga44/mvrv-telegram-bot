# MVRV Telegram Bot

A Telegram bot that scans the top 1000 coins on CoinMarketCap and lists those
with an estimated MVRV of 1.0 or below. The estimate uses only the 30-day price
change, so it is not true on-chain MVRV.

## Setup

1. Install the libraries: `pip install -r requirements.txt`
2. Get a Telegram token from BotFather and an API key from CoinMarketCap.
3. Add them to the bot, using environment variables or your local copy only.
   Never commit real keys.
4. Run the bot: `python your_file_name.py`

## Commands

`/start`, `/mvrv`, `/refresh`, `/subscribe`, `/unsubscribe`, `/count`, `/threshold`
