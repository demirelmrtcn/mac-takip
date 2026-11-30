# mac-takip

Beşiktaş maçlarının başlangıç, gol, kırmızı kart, kaçan penaltı ve sonucunu Telegram'a gönderir.
GitHub Actions her saat bakar; maça 3 saat kala işi başlatır, bitene kadar izler.
Veri: ESPN'in açık skor akışı (resmî belgesi yok; Türkiye Kupası ve Süper Kupa bulunmaz).

Gerekli secret'lar: `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`.
