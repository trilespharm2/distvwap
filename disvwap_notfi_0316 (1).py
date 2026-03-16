import os
import time
from datetime import datetime, time as dt_time
import webull.webull as webull
from tabulate import tabulate
import requests

class StockScreener:
    def __init__(self):
        self.wb = webull()
        self.last_notifications = {}
        self.BOT_TOKEN = os.environ.get('BOT_TOKEN')
        self.TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID')
        
    def send_telegram_notification(self, message):
        url = f"https://api.telegram.org/bot{self.BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": self.TELEGRAM_CHAT_ID,
            "text": message
        }
        try:
            response = requests.post(url, json=payload)
            response.raise_for_status()
            print(f"Telegram notification sent: {message}")
        except requests.exceptions.RequestException as e:
            print(f"Failed to send Telegram notification: {e}")

    def get_session(self):
        now = datetime.now()
        
        # Skip weekends (Saturday=5, Sunday=6)
        if now.weekday() >= 5:
            return None
        
        current_time = now.time()
        if dt_time(4, 0) <= current_time < dt_time(9, 30):
            return "premarket"
        elif dt_time(9, 30) <= current_time < dt_time(16, 0):
            return "regular"
        elif dt_time(16, 0) <= current_time < dt_time(20, 0):
            return "afterhours"
        else:
            return None

    def get_vwap_data(self, symbol):
        try:
            current_time = datetime.now().time()
            extend_trading = 1 if (dt_time(4, 0) <= current_time < dt_time(9, 30) or 
                                 dt_time(16, 0) <= current_time < dt_time(20, 0)) else 0
            
            bars = self.wb.get_bars(stock=symbol, interval='m1', count=1, extendTrading=extend_trading)
            if bars is not None and not bars.empty:
                return {
                    'vwap': bars['vwap'].iloc[0],
                    'candle_open': bars['open'].iloc[0]
                }
            return None
        except Exception as e:
            print(f"Error fetching VWAP data for {symbol}: {e}")
            return None

    def calculate_dist_vwap(self, candle_open, vwap):
        try:
            return ((candle_open / vwap) - 1) * 100
        except (TypeError, ZeroDivisionError):
            return None

    def should_notify(self, symbol, change_percentage, dist_vwap):
        if symbol not in self.last_notifications:
            self.last_notifications[symbol] = {'change': change_percentage, 'dist_vwap': dist_vwap}
            return True
        
        last_change = self.last_notifications[symbol]['change']
        last_dist_vwap = self.last_notifications[symbol]['dist_vwap']
        
        if (change_percentage - last_change > 50 or 
            dist_vwap - last_dist_vwap > 15):
            self.last_notifications[symbol] = {'change': change_percentage, 'dist_vwap': dist_vwap}
            return True
        return False

    def get_gainers(self, session):
        rank_type = {"premarket": "preMarket", "regular": "1d", "afterhours": "afterMarket"}[session]
        try:
            return self.wb.active_gainer_loser(direction='gainer', rank_type=rank_type, count=50)
        except Exception as e:
            print(f"Error fetching data: {e}")
            return None

    def process_gainers(self, gainers_data):
        if not gainers_data or 'data' not in gainers_data:
            print("No data available")
            return

        headers = ["Symbol", "Price", "Change%", "VWAP", "DistVWAP%"]
        rows = []

        for item in gainers_data['data']:
            ticker = item.get('ticker', {})
            values = item.get('values', {})
            
            symbol = ticker.get('symbol', 'N/A')
            price = float(values.get('price', 0))
            change_percentage = float(values.get('changeRatio', 0)) * 100

            if change_percentage <= 100:
                continue

            vwap_data = self.get_vwap_data(symbol)
            if vwap_data:
                vwap = vwap_data['vwap']
                dist_vwap = self.calculate_dist_vwap(vwap_data['candle_open'], vwap)
            else:
                vwap = 'N/A'
                dist_vwap = 'N/A'

            if isinstance(dist_vwap, (int, float)) and change_percentage > 100 and dist_vwap > 20:
                if self.should_notify(symbol, change_percentage, dist_vwap):
                    message = (f"Alert: {symbol}\nPrice: ${price:.2f}\n"
                             f"Change: {change_percentage:.2f}%\n"
                             f"DistVWAP: {dist_vwap:.2f}%")
                    self.send_telegram_notification(message)

            rows.append([
                symbol,
                f"${price:.2f}",
                f"{change_percentage:.2f}%",
                f"${vwap:.2f}" if isinstance(vwap, float) else vwap,
                f"{dist_vwap:.2f}%" if isinstance(dist_vwap, (int, float)) else dist_vwap
            ])

        if rows:
            print("\nGainers Screener:")
            print(tabulate(rows, headers=headers, tablefmt="grid"))
        else:
            print("\nNo stocks meeting criteria")

    def run(self):
        while True:
            try:
                session = self.get_session()
                if session:
                    gainers = self.get_gainers(session)
                    if gainers:
                        self.process_gainers(gainers)
                    sleep_time = 15
                else:
                    print("Market is currently closed")
                    sleep_time = 300  # 5 min when market closed

            except Exception as e:
                print(f"Error in main loop: {e}")
                self.send_telegram_notification(f"Error in main loop: {e}")
                sleep_time = 15
            
            time.sleep(sleep_time)

if __name__ == "__main__":
    screener = StockScreener()
    screener.run()
