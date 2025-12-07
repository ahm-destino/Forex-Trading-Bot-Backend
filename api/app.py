from flask import Flask, request, jsonify
from flask_cors import CORS
import MetaTrader5 as mt5
import pandas as pd
import pandas_ta as ta
import joblib
import threading
import dotenv

dotenv.get_key('')

app = Flask(__name__)

# These are my Universal Code blocks from my frontend

login = ''  # This is for users Broker Login Number
password = ""  # This is for users password
server = ""  # This is for users Broker Server
symbol = "EURUSD"
timeframe = mt5.TIMEFRAME_M5  # Here I selected my models timeframe which is 5minutes
usersDetails = {
    'preferred_sl' : 0.0,
    'preferred_tp' : 0.0,
    'username' : '',
    'accountBal': 0,
    'curr_open': 0,
    'open_price': 0,
    'spread': 0.0,
    'skippedTradesCount' : 0,
    'takenTradesCount': 0,
    'failedTradesCount': 0,
    'ticket': 0
}



# Here is to Prepare buy order request 
# #request = {
#         "action": mt5.TRADE_ACTION_DEAL,  # Immediate execution
#         "symbol": symbol,
#         "volume": 0.1,  # Lot size
#         "type": mt5.ORDER_TYPE_BUY,  # Or ORDER_TYPE_SELL
#         "price": mt5.symbol_info_tick(symbol).ask,  # For buy: ask; for sell: bid (but often ignored for market)
#         "sl": preferred_sl,  # Stop loss (optional)
#         "tp": preferred_tp,  # Take profit (optional)
#         "deviation": 20,  # Slippage tolerance in points
#         "magic": 123456,  # Magic number for identifying your orders
#         "comment": "Dubix Forex Bot Trade",
#         "type_time": mt5.ORDER_TIME_GTC,  # Good till cancel
#         "type_filling": mt5.ORDER_FILLING_IOC  # Immediate or cancel; options: FOK, RETURN
#     }



#This is to initialize the mt5 app
def initializeMetaTrader5():
    mt5.initialize()
    if not mt5.initialize():
        mt5.shutdown()
        quit()
        return jsonify("Failed to initialize MT5 terminal. Ensure the terminal is running.")
        
    else:
        return jsonify('MT5 API fetched Succefully')


# Attempt to login to the trading account
def logInMetaTrader5(login, password, server):
    print('I am here', password)
    success = mt5.login(int(login), password=password, server=server)
    print(password)
    print(login)
    print(server)
    
    if not success:
        return jsonify(f"Failed to login: {mt5.last_error()}") # If login fails, post report to frontend
        
    else:
        return jsonify('Login Successfully') # If login is successful, post report to frontend


#This is where I fetch the users acount details
def getUserAccountInfo():
    account_info = mt5.account_info()
    if account_info:
        print(f"Connected to account #{account_info.login}: Balance = {account_info.balance}, Equity = {account_info.equity}")
        usersDetails['curr_open'] = mt5.symbol_info_tick('EURUSD').bid
        usersDetails['accountBal'] = account_info.balance
        return jsonify({
            'userDetails' : usersDetails,
            'comment': f"Connected to account #{account_info.login}: Balance = {account_info.balance}, Equity = {account_info.equity}"
        })
    else:
        print("Failed to get account info")
        return jsonify({
            'comment': 'Failed to your load account info please reload this page or login again'
        })


# From this block of code is where I try to fetch my key indicators from my MT5 account
def getIndicators():

    # Here, I am fetching the last 200 (O,H,L,C) bars in my chart so that i can use them to engineer my features
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, 200)  # 0 = this is to get the most recent OHLC data
    
    if rates is None: #i.e if rate returns nothing then do the next block of code
        return jsonify(f"Failed to fetch rates: {mt5.last_error()}")
    else:
        df = pd.DataFrame(rates)
        return engineerCurrentMarketPrice(df)



def engineerCurrentMarketPrice(df):
    last_candle = df.iloc[-1]
    df['time'] = pd.to_datetime(df['time'], unit='s')  # Here, i converted my time to Pandas time stamp
    # Here, I am Extracting my  OHLC (Open, High, Low, Close) and current price
    df['Open'] = last_candle['open']

    usersDetails['open_price'] = df['Open'].to_dict()
    high = last_candle['high']
    low = last_candle['low']
    df['Close'] = last_candle['close']
    current_bid = mt5.symbol_info_tick(symbol).bid
    current_ask = mt5.symbol_info_tick(symbol).ask
    spread = current_ask - current_bid
    usersDetails['spread'] = spread
    print(f"Open: {df['Open']}, High: {high}, Low: {low}, Current Bid/Ask: {current_bid}/{current_ask} Spread: {spread}")
    return startIndicatorsPreprocessing(df)

# This block of code only runs if my frontend trigers a take-trade signal and post the signal to my server
def startIndicatorsPreprocessing(df):
    # Compute indicators using pandas_ta

    # RSI (default period 14)
    df['RSI'] = ta.rsi(df['close'], length=14)
    rsi = df['RSI'].iloc[-1]  # Latest RSI

    # MACD (EMA12, EMA26, Signal EMA9)
    macd = ta.macd(df['close'], fast=12, slow=26, signal=9)
    df = pd.concat([df, macd], axis=1)
    df['MACD'] = df['MACD_12_26_9']
    df['Signal_line'] = df['MACDs_12_26_9']
    histogram = df['MACDh_12_26_9'].iloc[-1]

    # EMA12 and EMA26 directly
    df['EMA_12'] = ta.ema(df['close'], length=12)
    df['EMA_26'] = ta.ema(df['close'], length=26)
    ema12 = df['EMA_12'].iloc[-1]
    ema26 = df['EMA_26'].iloc[-1]

    # ATR 14
    df['ATR'] = ta.atr(df['high'], df['low'], df['close'], length=14)
    atr14 = df['ATR'].iloc[-1]

    print(f"RSI: {rsi}")
    print(f"MACD Line: {df['MACD']}, Signal Line: {df['Signal_line']}, Histogram: {histogram}")
    print(f"EMA_12: {ema12}, EMA26: {ema26}")
    print(f"ATR14: {atr14}")

    recentIndicators = df[[ 'Open', 'Close', 'EMA_26', 'EMA_12', 'MACD', 'Signal_line', 'RSI', 'ATR']].iloc[-1] # Here is where I gathered all my recent Indicators
    return scaleCurrentMarketprice(recentIndicators)


def scaleCurrentMarketprice(recentIndicators):
    scaler = joblib.load('NEW SCALER FOR EURUSD BUYING MODEL.joblib')
    scaled_Indicators = scaler.transform(pd.DataFrame([recentIndicators])) #I scaled the figures with my trained scaler
    print(scaled_Indicators)
    return predictTrade(scaled_Indicators)


def predictTrade(scaled_Indicators):
    model = joblib.load('NEW XGB MODEL FOR EURUSD BUYING MODEL.joblib')
    tradePrediction = model.predict(scaled_Indicators) #and I then fed the scaled value into my pre-trained model to predict 
    return takeTrade(tradePrediction)


def takeTrade(tradePrediction):

    #This section of my code is to send the Order if the prediction is profit and the Spread is less than 0.4 pips
    if tradePrediction == 1  and usersDetails['spread'] <= 0.00004:

       # Here is where I am preparing my  buy order request (example: buy 0.1 lots of EURUSD at market)
       
        request = {
            "action": mt5.TRADE_ACTION_DEAL,  # Immediate execution
            "symbol": 'EURUSD',
            "volume": 0.1,  # Lot size
            "type": mt5.ORDER_TYPE_BUY,  # Or ORDER_TYPE_SELL
            "price": mt5.symbol_info_tick(symbol).ask,  # For buy: ask; for sell: bid (but often ignored for market)
            "sl": 0.0,  # Stop loss (optional)
            "tp": 0.0,  # Take profit (optional)
            "deviation": 20,  # Slippage tolerance in points
            "magic": 123456,  # Magic number for identifying your orders
            "comment": "My forex Bot trade",
            "type_time": mt5.ORDER_TIME_GTC,  # Good till cancel
            "type_filling": mt5.ORDER_FILLING_FOK  # Immediate or cancel; options: FOK, RETURN
        }

        # Send the order
        result = mt5.order_send(request)
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            usersDetails['failedTradesCount'] += 1
            return jsonify({
                'comment': f"Order failed: {result.comment}",
                'failedTrades': usersDetails['failedTradesCount']
            })
        else:
            timer()
            ticket = result.order
            usersDetails['takenTradesCount'] + 1
            usersDetails['ticket'] = ticket
            positions = mt5.positions_get(ticket=ticket)
            if positions:
                position = positions[0]
                open_price = position.price_open
                
            return jsonify({
                    'comment': f"Order placed: Ticket = {result.order}, Volume = {result.volume}",
                    'takenTrade': usersDetails['takenTradesCount'],
                    'openPrice': open_price
                })
            
            

            
    else:
        usersDetails['skippedTradesCount'] += 1
        print('Skip trade')
        
        return jsonify({
            'comment': f' Prediction is {tradePrediction} and the spread is {usersDetails['spread']} Number of trades skipped so far {usersDetails['skippedTradesCount']}',
            'skippedTrades': usersDetails['skippedTradesCount']
        })


# I am having a bug in my timer, it is not calling off my trade afyter 5 minutes and i need to look into that later
def timer():
    counter = 0
    countdown = None
    def timeTicking():
        nonlocal counter, countdown

        counter += 1
        if counter == 300: #This is 60seconds multiplied by 5minutes
            abortTrade()
            return
        countdown = threading.Timer(1, timeTicking)
        countdown.start()
    timeTicking()



def abortTrade():
    print('Aborting Trade now')
     # Here is where I am preparing my close order request  
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": 0.1,
        "type": mt5.ORDER_TYPE_SELL,
        "position": usersDetails['ticket'],  #  REQUIRED
        "price": mt5.symbol_info_tick(symbol).bid,
        "deviation": 20,
        "magic": 123456,
        "comment": "Bot closing trade",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_FOK, 
    }

    result = mt5.order_send(request)
    print(result)

    if result.retcode == mt5.TRADE_RETCODE_DONE:
        return "Trade closed successfully"
    
    else:
        return "Failed to close trade:", result.comment
        
    
    

    


    

    







CORS(app)

print(__name__)

#This route is to start mt5 from the moment I load my login page the fetch is done in my frontend in AuthenticationLayout page 
@app.route('/initialize-mt5', methods=['POST'])
def initialize_mt5_route():
    return initializeMetaTrader5(), 200

#This route is to get the users authentication info from the frontend in my Login page
@app.route('/get-authentication-info', methods=['POST'])
def user():
    loginInfo = request.get_json()
    print(loginInfo)
    login = loginInfo.get('loginKey')  # This is for users Broker Login Number
    password = loginInfo.get('password') # This is for users password
    server = loginInfo.get('serverAddress') # This is for users Broker Server
    return logInMetaTrader5(login, password, server), 200


#This route is to get the users trading preference from the frontend in my Settings page
@app.route('/users-trading-preference', methods= [ 'POST']) 
def getUserDetails():
    data = request.get_json()
    usersDetails['preferred_sl'] = data.get('sl')
    usersDetails['preferred_tp'] = data.get('tp')
    usersDetails['username'] = data.get('name')
    print(data)
    print(usersDetails)
    return jsonify('Profile Updated Successfully'), 200


#This route is to get the users account details from mt5
@app.route('/get-users-trading-details')
def getUserTradingDetails():
    return getUserAccountInfo(), 200

@app.route('/fetch-indicators-and-predict-trade', methods=['GET'])
def fetchIndicatorsAndPredictTrade():
    return getIndicators(), 200





if __name__ == '__main__':
    app.run(debug=True, use_reloader=True)
