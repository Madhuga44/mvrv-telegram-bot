import requests
import telebot
import time
import schedule
import threading
from datetime import datetime
import random
from requests.exceptions import Timeout, ConnectionError, RequestException
import json
import os

# Configuration
TELEGRAM_TOKEN = ""  # Get from BotFather
COINMARKETCAP_API_KEY = ""  # Get from CoinMarketCap



# Initialize the bot
bot = telebot.TeleBot(TELEGRAM_TOKEN)

# Configuration for coin tracking
TOP_COINS_TO_TRACK = 1000  # Changed: Now only tracking top 1000 coins by rank
MVRV_THRESHOLD = 1.0  # Looking for coins with MVRV below 1.0
MAX_RETRIES = 3  # Number of retries for API calls
TIMEOUT_SECONDS = 30  # Timeout for API requests
CACHE_FILE = "coin_cache.json"  # File to cache coin data
CACHE_EXPIRY = 3600  # Cache expiry in seconds (1 hour)
MIN_VOLUME = 5000  # Minimum 24h volume in USD

def load_cache():
    """Load cached coin data if available and not expired"""
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r') as f:
                cache = json.load(f)
                
            # Check if cache is still valid
            if time.time() - cache.get('timestamp', 0) < CACHE_EXPIRY:
                print(f"Using cached data from {datetime.fromtimestamp(cache.get('timestamp')).strftime('%Y-%m-%d %H:%M:%S')}")
                return cache.get('data', [])
            else:
                print("Cache expired, fetching fresh data")
        except Exception as e:
            print(f"Error loading cache: {e}")
    
    return None

def save_cache(data):
    """Save coin data to cache file"""
    try:
        cache = {
            'timestamp': time.time(),
            'data': data
        }
        
        with open(CACHE_FILE, 'w') as f:
            json.dump(cache, f)
            
        print(f"Data cached at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    except Exception as e:
        print(f"Error saving cache: {e}")

def get_top_coins(limit=1000, use_cache=True):
    """Get top 1000 cryptocurrencies by market cap with improved error handling and caching"""
    # Try to use cached data first if requested
    if use_cache:
        cached_data = load_cache()
        if cached_data:
            # Filter cached data to only include top 1000 ranked coins
            top_ranked_coins = [coin for coin in cached_data if coin.get('cmc_rank', float('inf')) <= 1000]
            if len(top_ranked_coins) >= 900:  # If we have most of the top 1000 in cache
                print(f"Using {len(top_ranked_coins)} top ranked coins from cache")
                return top_ranked_coins
            else:
                print("Cached data doesn't have enough top ranked coins, fetching fresh data")
    
    url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/listings/latest"
    
    all_coins = []
    
    # Calculate how many API calls we need (100 coins per call)
    calls_needed = (limit + 99) // 100
    
    for i in range(calls_needed):
        start = i * 100 + 1
        current_limit = min(100, limit - len(all_coins))
        
        if current_limit <= 0:
            break
        
        parameters = {
            'start': str(start),
            'limit': str(current_limit),
            'convert': 'USD',
            'sort': 'market_cap',  # Ensure we get coins sorted by market cap
            'sort_dir': 'desc'     # Get highest market cap first
        }
        
        headers = {
            'X-CMC_PRO_API_KEY': COINMARKETCAP_API_KEY
        }
        
        # Add retry logic
        for retry in range(MAX_RETRIES):
            try:
                print(f"Fetching coins {start} to {start + current_limit - 1}... (Attempt {retry+1}/{MAX_RETRIES})")
                
                # Add timeout parameter
                response = requests.get(url, headers=headers, params=parameters, timeout=TIMEOUT_SECONDS)
                data = response.json()
                
                if response.status_code == 200:
                    # Filter by rank here just to be sure
                    ranked_coins = [coin for coin in data['data'] if coin.get('cmc_rank', float('inf')) <= 1000]
                    all_coins.extend(ranked_coins)
                    print(f"Successfully fetched batch of {len(ranked_coins)} ranked coins")
                    
                    # Save incremental progress to cache after each successful batch
                    if len(all_coins) % 500 == 0 or len(all_coins) >= limit:
                        save_cache(all_coins)
                    
                    # Add a random delay to avoid hitting rate limits (3-6 seconds)
                    delay = 3 + (random.random() * 3)
                    print(f"Waiting {delay:.1f} seconds before next request...")
                    time.sleep(delay)
                    break  # Success, exit retry loop
                else:
                    error_msg = data.get('status', {}).get('error_message')
                    print(f"Error: {error_msg}")
                    
                    # Check if we've hit rate limits and need a longer pause
                    if "rate limit" in str(error_msg).lower():
                        pause_time = 60 + (random.random() * 60)  # 60-120 seconds
                        print(f"Rate limit reached. Pausing for {pause_time:.0f} seconds...")
                        time.sleep(pause_time)
                    elif retry < MAX_RETRIES - 1:  # Don't sleep on the last retry
                        pause_time = 10 * (retry + 1)  # Exponential backoff
                        print(f"Request failed. Retrying in {pause_time} seconds...")
                        time.sleep(pause_time)
            
            except (Timeout, ConnectionError) as e:
                print(f"Network error: {e}")
                if retry < MAX_RETRIES - 1:  # Don't sleep on the last retry
                    pause_time = 15 * (retry + 1)  # Longer backoff for network errors
                    print(f"Connection issue. Retrying in {pause_time} seconds...")
                    time.sleep(pause_time)
            
            except Exception as e:
                print(f"Unexpected error fetching coins: {e}")
                if retry < MAX_RETRIES - 1:
                    time.sleep(5)
        
        else:  # This else belongs to the for loop, executed if no break occurred (all retries failed)
            print(f"Failed to fetch batch after {MAX_RETRIES} attempts. Continuing with next batch.")
    
    # Ensure we only track top 1000 coins by rank
    top_ranked_coins = [coin for coin in all_coins if coin.get('cmc_rank', float('inf')) <= 1000]
    
    # Save final results to cache
    save_cache(top_ranked_coins)
    
    print(f"Successfully fetched total of {len(top_ranked_coins)} top ranked coins")
    return top_ranked_coins

def estimate_mvrv(coin_data):
    """Estimate MVRV based on available metrics - simplified and more generous"""
    try:
        market_cap = coin_data['quote']['USD']['market_cap']
        if market_cap is None or market_cap <= 0:
            return None
            
        # Get recent price changes
        percent_change_30d = coin_data['quote']['USD'].get('percent_change_30d')
        if percent_change_30d is None:
            percent_change_30d = 0
        
        # New simplified MVRV calculation - more likely to find coins below threshold
        if percent_change_30d < 0:
            # If price has been falling, realized cap is likely higher
            # Making this calculation more aggressive to find more coins
            adjustment = min(abs(percent_change_30d) / 150, 0.25)  # Less aggressive adjustment
            realized_cap = market_cap * (1 + adjustment)
        else:
            # If price has been rising, realized cap is likely lower
            adjustment = min(percent_change_30d / 300, 0.1)  # Less aggressive adjustment
            realized_cap = market_cap * (1 - adjustment)
        
        # Ensure we don't divide by zero or get extreme values
        realized_cap = max(realized_cap, market_cap * 0.2)  # Ensure realized cap is at least 20% of market cap
        
        # Calculate MVRV
        mvrv = market_cap / realized_cap
        
        # Added debug logging to understand values
        if mvrv <= MVRV_THRESHOLD:
            print(f"Coin: {coin_data.get('name')} - Rank: {coin_data.get('cmc_rank')} - MVRV: {mvrv:.3f} - MC: ${market_cap:,.0f} - 30d Change: {percent_change_30d:.1f}%")
        
        return mvrv
        
    except Exception as e:
        print(f"Error calculating MVRV for {coin_data.get('name')}: {e}")
        return None

def get_undervalued_coins(force_refresh=False):
    """Get coins with MVRV below the threshold from the top 1000 coins"""
    coins = get_top_coins(TOP_COINS_TO_TRACK, use_cache=not force_refresh)
    undervalued = []
    calculated_count = 0
    above_threshold_count = 0
    below_volume_count = 0
    error_count = 0
    
    print(f"Analyzing {len(coins)} top ranked coins for MVRV below {MVRV_THRESHOLD}...")
    
    for coin in coins:
        mvrv = estimate_mvrv(coin)
        calculated_count += 1
        
        if mvrv is not None and mvrv <= MVRV_THRESHOLD:
            # Get additional data for filtered coins
            try:
                price = coin['quote']['USD']['price']
                market_cap = coin['quote']['USD']['market_cap']
                percent_change_24h = coin['quote']['USD'].get('percent_change_24h', 0) or 0
                percent_change_7d = coin['quote']['USD'].get('percent_change_7d', 0) or 0
                volume_24h = coin['quote']['USD'].get('volume_24h', 0) or 0
                
                # Calculate market cap to volume ratio (lower is better)
                if volume_24h and volume_24h > 0:
                    mcap_to_vol = market_cap / volume_24h
                else:
                    mcap_to_vol = float('inf')
                
                # Additional filtering - ignore coins with extremely low volume
                if volume_24h < MIN_VOLUME:
                    below_volume_count += 1
                    continue
                
                undervalued.append({
                    'symbol': coin['symbol'],
                    'name': coin['name'],
                    'price': price,
                    'market_cap': market_cap,
                    'percent_change_24h': percent_change_24h,
                    'percent_change_7d': percent_change_7d,
                    'volume_24h': volume_24h,
                    'mcap_to_vol': mcap_to_vol,
                    'mvrv': mvrv,
                    'rank': coin.get('cmc_rank', 0)
                })
            except Exception as e:
                error_count += 1
                print(f"Error processing data for {coin.get('name')}: {e}")
        else:
            if mvrv is not None:
                above_threshold_count += 1
    
    # Sort by MVRV (ascending)
    undervalued.sort(key=lambda x: x['mvrv'])
    
    # Print detailed stats
    print(f"Total coins analyzed: {calculated_count}")
    print(f"Coins with MVRV above {MVRV_THRESHOLD}: {above_threshold_count}")
    print(f"Coins below volume threshold (${MIN_VOLUME}): {below_volume_count}")
    print(f"Errors during processing: {error_count}")
    print(f"Found {len(undervalued)} coins with MVRV below {MVRV_THRESHOLD}")
    
    return undervalued

@bot.message_handler(commands=['start'])
def handle_start(message):
    """Handle /start command"""
    bot.reply_to(message, 
                f"👋 Welcome to the MVRV Tracker Bot!\n\n"
                f"I track cryptocurrencies within the top 1000 by rank that have MVRV ratios below {MVRV_THRESHOLD}, "
                f"which may indicate undervalued assets.\n\n"
                f"Commands:\n"
                f"/mvrv - Get top 1000 coins with MVRV < {MVRV_THRESHOLD} right now\n"
                f"/refresh - Force refresh data instead of using cache\n"
                f"/subscribe - Get daily MVRV reports\n"
                f"/unsubscribe - Stop daily reports\n"
                f"/count - Show how many coins are being tracked\n"
                f"/threshold - Show current MVRV threshold")

@bot.message_handler(commands=['count'])
def handle_count(message):
    """Handle /count command to show how many coins are tracked"""
    bot.reply_to(message, f"This bot is currently tracking the top {TOP_COINS_TO_TRACK} cryptocurrencies by market cap ranking.")

@bot.message_handler(commands=['threshold'])
def handle_threshold(message):
    """Handle /threshold command to show current MVRV threshold"""
    bot.reply_to(message, f"Currently looking for cryptocurrencies with MVRV below {MVRV_THRESHOLD} and minimum 24h volume of ${MIN_VOLUME}")

@bot.message_handler(commands=['refresh'])
def handle_refresh(message):
    """Handle /refresh command to force refresh data"""
    bot.reply_to(message, f"Forcing a refresh of cryptocurrency data. This may take several minutes...")
    
    try:
        # Use threading to not block the bot
        threading.Thread(target=lambda: get_undervalued_coins(force_refresh=True)).start()
        
        # Send confirmation
        bot.send_message(message.chat.id, "Data refresh has been initiated. You can use /mvrv in a few minutes to see updated results.")
        
    except Exception as e:
        bot.reply_to(message, f"Error starting refresh: {str(e)}")

@bot.message_handler(commands=['mvrv'])
def handle_mvrv(message):
    """Handle /mvrv command"""
    # First send a "working on it" message
    processing_msg = bot.reply_to(message, f"Fetching top 1000 cryptocurrencies with MVRV below {MVRV_THRESHOLD}... This may take a few minutes.")
    
    try:
        # Get the data
        undervalued = get_undervalued_coins()
        
        if not undervalued:
            bot.send_message(message.chat.id, f"No cryptocurrencies in the top 1000 with MVRV below {MVRV_THRESHOLD} found at the moment. Try using /refresh to update the data.")
            return
            
        # Send a header message
        header = f"🔍 *TOP 1000 CRYPTOCURRENCIES WITH MVRV < {MVRV_THRESHOLD}*\n\n"
        header += f"_Found {len(undervalued)} undervalued cryptocurrencies_\n"
        header += "_Sending them one by one..._\n"
        bot.send_message(message.chat.id, header, parse_mode='Markdown')
        time.sleep(1)
        
        # Send one message per coin to avoid length issues
        for i, coin in enumerate(undervalued):
            coin_text = f"*{i+1}. {coin['name']} ({coin['symbol']})*\n"  # Added numbering
            coin_text += f"Rank: #{coin['rank']}\n"
            coin_text += f"Price: ${coin['price']:.6f}\n"
            coin_text += f"Est. MVRV: {coin['mvrv']:.3f}\n"
            coin_text += f"24h Change: {coin['percent_change_24h']:.2f}%\n"
            coin_text += f"7d Change: {coin['percent_change_7d']:.2f}%\n"
            coin_text += f"Market Cap: ${coin['market_cap']:,.0f}\n"
            coin_text += f"24h Volume: ${coin['volume_24h']:,.0f}\n"
            
            bot.send_message(message.chat.id, coin_text, parse_mode='Markdown')
            time.sleep(0.5)  # Short delay between messages
        
        # Send a footer
        footer = "\n⚠️ _Note: MVRV values are estimated based on available data._"
        footer += f"\n_Updated: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}_"
        bot.send_message(message.chat.id, footer, parse_mode='Markdown')
        
    except Exception as e:
        bot.reply_to(message, f"Error fetching data: {str(e)}")
        print(f"Error in handle_mvrv: {e}")

# Store subscribed users
subscribed_users = set()

@bot.message_handler(commands=['subscribe'])
def handle_subscribe(message):
    """Handle /subscribe command"""
    chat_id = message.chat.id
    subscribed_users.add(chat_id)
    bot.reply_to(message, "✅ You're now subscribed to daily MVRV reports at 8:00 UTC!")

@bot.message_handler(commands=['unsubscribe'])
def handle_unsubscribe(message):
    """Handle /unsubscribe command"""
    chat_id = message.chat.id
    if chat_id in subscribed_users:
        subscribed_users.remove(chat_id)
    bot.reply_to(message, "❌ You've been unsubscribed from daily MVRV reports.")

def send_daily_report():
    """Send daily reports to all subscribed users"""
    if not subscribed_users:
        return
        
    try:
        undervalued = get_undervalued_coins(force_refresh=True)  # Always use fresh data for daily reports
        
        if not undervalued:
            for chat_id in subscribed_users:
                try:
                    bot.send_message(chat_id, f"No cryptocurrencies in the top 1000 with MVRV below {MVRV_THRESHOLD} found at the moment.")
                except Exception as e:
                    print(f"Error sending to {chat_id}: {e}")
            return
        
        # Prepare messages
        header = f"🔍 *DAILY MVRV REPORT - TOP 1000 COINS WITH MVRV < {MVRV_THRESHOLD}*\n\n"
        header += f"_Found {len(undervalued)} undervalued cryptocurrencies_\n"
        
        footer = "\n⚠️ _Note: MVRV values are estimated based on available data._"
        footer += f"\n_Updated: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}_"
        
        for chat_id in subscribed_users:
            try:
                # Send header
                bot.send_message(chat_id, header, parse_mode='Markdown')
                time.sleep(1)
                
                # Send each coin as a separate message
                for i, coin in enumerate(undervalued):
                    if i >= 20:  # Limit to 20 coins for daily reports
                        remaining = len(undervalued) - 20
                        bot.send_message(chat_id, f"_...and {remaining} more coins. Use /mvrv to see the complete list._", parse_mode='Markdown')
                        break
                        
                    coin_text = f"*{i+1}. {coin['name']} ({coin['symbol']})*\n"  # Added numbering
                    coin_text += f"Rank: #{coin['rank']}\n"
                    coin_text += f"Price: ${coin['price']:.6f}\n"
                    coin_text += f"Est. MVRV: {coin['mvrv']:.3f}\n"
                    coin_text += f"24h Change: {coin['percent_change_24h']:.2f}%\n"
                    coin_text += f"Market Cap: ${coin['market_cap']:,.0f}\n"
                    coin_text += f"24h Volume: ${coin['volume_24h']:,.0f}\n"
                    
                    bot.send_message(chat_id, coin_text, parse_mode='Markdown')
                    time.sleep(0.5)
                
                # Send footer
                bot.send_message(chat_id, footer, parse_mode='Markdown')
                
            except Exception as e:
                print(f"Error sending to {chat_id}: {e}")
    except Exception as e:
        print(f"Error in daily report: {e}")

def schedule_checker():
    """Run the scheduler"""
    schedule.every().day.at("08:00").do(send_daily_report)
    
    while True:
        schedule.run_pending()
        time.sleep(60)

if __name__ == "__main__":
    # Start the scheduler in a separate thread
    scheduler_thread = threading.Thread(target=schedule_checker)
    scheduler_thread.daemon = True
    scheduler_thread.start()
    
    # Start the bot
    print(f"Bot started! Tracking top {TOP_COINS_TO_TRACK} cryptocurrencies with MVRV below {MVRV_THRESHOLD}.")
    bot.polling(none_stop=True)
