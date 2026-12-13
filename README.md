# METALYUM – Personel Giriş Takip / نظام حضور العاملين

Flask + SQLite. Tek dosya veritabanı, harici servis yok.

## Kurulum (yerel / sunucu)
    pip install -r requirements.txt
    export ATT_INSTANCE=./data          # veritabanı klasörü
    export ATT_SECRET=$(python -c "import secrets;print(secrets.token_hex(32))")   # sabit tutun
    python app.py adduser yonetici --role adm --name "Yönetici"     # şifre sorulur (min 8)
    python app.py adduser guvenlik --role grd --name "Güvenlik"
    python app.py run --host 0.0.0.0 --port 8000

HTTPS arkasında çalıştırırken `ATT_HTTPS=1` ayarlayın (Secure cookie).

## PythonAnywhere
1. Dosyaları yükleyin, sanal ortamda `pip install Flask`.
2. Web sekmesi > WSGI dosyasında: `from app import app as application`
3. Ortam değişkenleri (WSGI dosyasının başında `os.environ[...]`): ATT_INSTANCE, ATT_SECRET, ATT_HTTPS=1
4. Bash konsolunda `python app.py adduser ...` ile kullanıcıları oluşturun.
5. Ücretsiz hesapta her ay "Run until 1 month from today" düğmesine basın.

## Yedek
Yönetici > Çalışanlar sayfası > "Yedeği indir", ya da `python app.py backup`.
Düzenli (haftalık) indirip saklayın.

## Notlar
- Saat sunucudan alınır (UTC+3). Güvenlik görevlisi yalnızca bugünün kaydını yazabilir.
- Biyometrik veri yok. Personel bilgilendirilmelidir (KVKK).
- Çalışan silme = listeden kaldırma; geçmiş kayıtlar korunur.
