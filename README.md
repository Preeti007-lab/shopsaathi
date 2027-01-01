# 🛒 ShopSaathi — AI Kirana Assistant

[![Streamlit](https://img.shields.io/badge/Streamlit-Multi--Page%20UI-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Supabase](https://img.shields.io/badge/Supabase-Postgres%20%26%20Realtime-3ECF8E?logo=supabase&logoColor=white)](https://supabase.com/)
[![Gemini](https://img.shields.io/badge/Gemini-Structured%20JSON-4285F4?logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)

**ShopSaathi** is a hackathon-ready billing, khata (`udhaar`), and inventory copilot built for neighborhood kirana stores. Type natural-language updates (Hinglish or English), confirm before saving, watch stock and balances stay synchronized in Supabase, and roll back mistakes in one click.

---

## ✨ What’s Inside

* **🏠 Home:** Hero overview, daily sales KPIs (`cash`, `upi`, `udhaar`), low-stock watchlist, top pending `udhaar` balances, and a direct jump to billing.
* **✨ AI Billing:** Natural-language parser backed by Gemini with model fallback, a **Confirm Before Saving** preview, and a collapsible technical JSON inspector.
* **📦 Inventory:** Searchable stock view (`products`), reorder-level watch, and CSV restock export (`render_restock_export`).
* **💳 Udhaar:** Customer balance tracking (`customers`), ledger history (`udhaar_entries`), and repayment/reminder hooks (`render_udhaar_section`).
* **🧾 Transactions:** Full audit log (`transactions`) with payment-mode filtering and rolled-back (`is_undone`) visibility.
* **⚙️ Demo Settings:** Quick customer creation and guarded demo-state hooks for live presentations.
* **↩️ Undo Last Sale:** Sidebar rollback that marks the latest active transaction undone and restores `products.stock_qty`, `customers.udhaar_balance`, and `udhaar_entries`.

---

## 🗂️ Project Structure

```text
ShopSaathi/
├── app.py              # Entry point, Gemini parsing, Supabase writes & 4-table undo rollback
├── ui_components.py    # Modular multi-page UI shell, theme CSS, KPIs, and tab routing
├── features.py         # Confirm card, daily summary, restock export, and udhaar helpers
├── kirana_snake.html   # Optional browser mini-game for breaks
├── requirements.txt    # Python dependencies
├── .gitignore          # Keeps .env and local caches out of Git
└── .env                # Local secrets (never commit)
```

---

## 🚀 Quick Start

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment variables** (`.env` locally, or **App settings → Secrets** on Streamlit Cloud)
   ```env
   SUPABASE_URL=[https://your-project.supabase.co](https://your-project.supabase.co)
   SUPABASE_KEY=your-supabase-key
   GEMINI_API_KEY=your-gemini-api-key
   ```

3. **Run the app**
   ```bash
   streamlit run app.py
   ```

---

## 🐍 Bonus: Kirana Snake (Mini HTML5 Game)

[Play Kirana Snake] https://preeti007-lab.github.io/shopsaathi/kirana_snake.html

Save the code below as `kirana_snake.html` in the project root and double-click it to open in any browser.

<details>
<summary>Click to view <code>kirana_snake.html</code> source</summary>

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Kirana Snake — ShopSaathi Break</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #101828; color: #f9fafb; display: grid; place-items: center; min-height: 100vh; margin: 0; }
    .wrap { text-align: center; }
    canvas { background: #fff8eb; border: 4px solid #166534; border-radius: 12px; display: block; margin: 12px auto; }
    button { padding: 8px 16px; border: 0; border-radius: 8px; background: #16a34a; color: #fff; font-weight: 600; cursor: pointer; }
  </style>
</head>
<body>
  <div class="wrap">
    <h2>🛒 Kirana Snake</h2>
    <div>Score: <span id="score">0</span> | Best: <span id="best">0</span></div>
    <canvas id="board" width="360" height="360"></canvas>
    <button onclick="resetGame()">Restart (Space)</button>
  </div>
  <script>
    const canvas = document.getElementById("board"), ctx = canvas.getContext("2d");
    const size = 20, cells = canvas.width / size;
    let snake, dir, nextDir, food, score, best = 0, timer, gameOver;

    function randCell() { return { x: Math.floor(Math.random() * cells), y: Math.floor(Math.random() * cells) }; }
    function resetGame() {
      snake = [{ x: 8, y: 9 }, { x: 7, y: 9 }, { x: 6, y: 9 }];
      dir = nextDir = { x: 1, y: 0 };
      food = randCell(); score = 0; gameOver = false;
      document.getElementById("score").textContent = score;
      clearInterval(timer);
      timer = setInterval(tick, 120);
    }
    document.addEventListener("keydown", e => {
      if (e.key === "ArrowUp" && dir.y !== 1) nextDir = { x: 0, y: -1 };
      if (e.key === "ArrowDown" && dir.y !== -1) nextDir = { x: 0, y: 1 };
      if (e.key === "ArrowLeft" && dir.x !== 1) nextDir = { x: -1, y: 0 };
      if (e.key === "ArrowRight" && dir.x !== -1) nextDir = { x: 1, y: 0 };
      if (e.code === "Space" && gameOver) resetGame();
    });
    function tick() {
      if (gameOver) return;
      dir = nextDir;
      const head = { x: snake[0].x + dir.x, y: snake[0].y + dir.y };
      if (head.x < 0 || head.y < 0 || head.x >= cells || head.y >= cells || snake.some(s => s.x === head.x && s.y === head.y)) {
        gameOver = true; clearInterval(timer); draw(true); return;
      }
      snake.unshift(head);
      if (head.x === food.x && head.y === food.y) {
        score += 10; best = Math.max(best, score);
        document.getElementById("score").textContent = score;
        document.getElementById("best").textContent = best;
        food = randCell();
      } else snake.pop();
      draw(false);
    }
    function draw(ended) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#ea580c";
      ctx.fillRect(food.x * size + 2, food.y * size + 2, size - 4, size - 4);
      snake.forEach((s, i) => {
        ctx.fillStyle = i === 0 ? "#14532d" : "#22c55e";
        ctx.fillRect(s.x * size + 1, s.y * size + 1, size - 2, size - 2);
      });
      if (ended) {
        ctx.fillStyle = "rgba(16,24,40,0.72)"; ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#fff"; ctx.font = "bold 22px system-ui"; ctx.textAlign = "center";
        ctx.fillText("Stock Out! Press Space", canvas.width / 2, canvas.height / 2);
      }
    }
    resetGame();
  </script>
</body>
</html>
```

</details>

---

## 🛡️ Demo Notes

* Use test or clearly synthetic phone numbers in `customers` before triggering outbound reminders.
* Keep `request_id` / idempotency guards intact so double-clicks never duplicate sales or rollbacks.
*
