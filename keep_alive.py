# keep_alive.py
import os
from flask import Flask
from threading import Thread

app = Flask(__name__)

@app.route("/")
def home():
    return "✅ Crypto Bot is alive and monitoring signals!"

def run():
    port = int(os.environ.get("PORT", 10000))  # Render pasa el puerto en $PORT
    app.run(host="0.0.0.0", port=port)

def keep_alive():
    Thread(target=run, daemon=True).start()
