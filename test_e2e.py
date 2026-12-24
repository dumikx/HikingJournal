"""Test end-to-end pe SQLite + stocare locala.

Genereaza un GPX sintetic (urcare 800 -> 2100 m, ~6 km) si doua poze JPEG:
una cu EXIF in fereastra turei (trebuie plasata pe traseu), una cu EXIF
in afara ferestrei (trebuie respinsa). Apoi ruleaza tot fluxul prin
Flask test client: login, creare tura, detaliu, index, editare, stergere poza.
"""
import io
import math
import re
import sys
from datetime import datetime, timedelta, timezone

from PIL import Image

sys.path.insert(0, ".")
from app import create_app  # noqa: E402

START = datetime(2026, 6, 27, 6, 0, tzinfo=timezone.utc)


def make_gpx():
    pts = []
    n = 400
    for i in range(n):
        lat = 45.3660 + i * 0.0001          # ~ nord, Retezat-ish
        lon = 22.8800 + i * 0.00005 + 0.0006 * math.sin(i / 18)  # serpentine
        ele = 800 + 1300 * (i / (n - 1)) + (3 if i % 7 == 0 else 0)  # jitter mic
        t = START + timedelta(seconds=i * 45)  # 5 ore total
        pts.append(
            f'<trkpt lat="{lat:.6f}" lon="{lon:.6f}"><ele>{ele:.1f}</ele>'
            f'<time>{t.strftime("%Y-%m-%dT%H:%M:%SZ")}</time></trkpt>'
        )
    return (
        '<?xml version="1.0"?><gpx version="1.1" creator="test" '
        'xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
        + "".join(pts) + "</trkseg></trk></gpx>"
    ).encode()


def make_photo(taken_local: datetime) -> bytes:
    img = Image.new("RGB", (320, 240), (60, 90, 70))
    exif = Image.Exif()
    exif[306] = taken_local.strftime("%Y:%m:%d %H:%M:%S")  # DateTime
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


app = create_app()
app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
c = app.test_client()

# --- login ---
r = c.post("/auth/login", data={"username": "dumi", "password": "test123"},
           follow_redirects=True)
assert r.status_code == 200 and "Turele mele" in r.get_data(as_text=True), "login esuat"
print("login: OK")

# --- creare tura ---
gpx = make_gpx()
photo_in = make_photo(datetime(2026, 6, 27, 11, 30))    # 08:30 UTC — pe traseu
photo_out = make_photo(datetime(2026, 6, 27, 22, 0))    # 19:00 UTC — dupa tura
r = c.post(
    "/trail/new",
    data={
        "title": "Test Peleaga", "date": "2026-06-27", "massif": "Retezat",
        "peak": "Peleaga 2509m", "marcaj": "banda_rosie", "notes": "Zi superba.\nCreasta libera.",
        "gpx": (io.BytesIO(gpx), "tura.gpx"),
        "photos": [(io.BytesIO(photo_in), "in.jpg"), (io.BytesIO(photo_out), "out.jpg")],
    },
    content_type="multipart/form-data",
    follow_redirects=True,
)
html = r.get_data(as_text=True)
assert r.status_code == 200, f"creare esuata: {r.status_code}"
assert "Test Peleaga" in html and "2 poze" in html
print("creare tura: OK")

with app.app_context():
    from app.models import Photo, Trail
    t = Trail.query.first()
    print(f"  distanta: {t.distance_km} km (asteptat ~6.1)")
    print(f"  urcare:   {t.ascent_m} m (asteptat ~1300, jitter 3m filtrat)")
    print(f"  coborare: {t.descent_m} m (asteptat ~0)")
    print(f"  elevatie: {t.elev_min_m}-{t.elev_max_m} m")
    print(f"  durata:   {t.duration_min} min (asteptat ~299)")
    print(f"  track simplificat: {len(t.track)} puncte din 400")
    assert 4.5 < t.distance_km < 7.5
    assert 1250 <= t.ascent_m <= 1400
    assert t.descent_m < 60
    assert 290 <= t.duration_min <= 305
    assert 10 < len(t.track) < 400

    ph = Photo.query.order_by(Photo.filename).all()
    p_in = next(p for p in ph if p.filename == "in.jpg")
    p_out = next(p for p in ph if p.filename == "out.jpg")
    assert p_in.on_track and p_in.lat is not None, "poza din fereastra nu a fost plasata"
    assert not p_out.on_track and p_out.lat is None, "poza din afara ferestrei a fost plasata gresit"
    print(f"  poza in fereastra plasata la ({p_in.lat:.4f},{p_in.lng:.4f}); poza tarzie respinsa")
    trail_id = t.id
    photo_out_id = p_out.id
print("statistici + potrivire poze: OK")

# --- pagini ---
r = c.get(f"/trail/{trail_id}")
html = r.get_data(as_text=True)
assert r.status_code == 200
for needle in ["Test Peleaga", "trail-map", "profile", "Gânduri", "Lucruri învățate", "banda_rosie", "Poze (2)"]:
    assert needle in html, f"lipseste din detaliu: {needle}"
print("pagina detaliu: OK")

r = c.get("/")
html = r.get_data(as_text=True)
assert "Test Peleaga" in html and "spark" in html and "opentopomap" in html
assert re.search(r"<b>1</b> ture", html)
print("pagina index (harta + card + sparkline): OK")

# --- filtre ---
assert "Test Peleaga" in c.get("/?year=2026&massif=Retezat").get_data(as_text=True)
assert "Test Peleaga" not in c.get("/?year=2020").get_data(as_text=True)
print("filtre an/masiv: OK")

# --- descarcare GPX ---
r = c.get(f"/trail/{trail_id}/gpx")
assert r.status_code == 200 and b"<gpx" in r.data
print("descarcare GPX: OK")

# --- editare ---
r = c.post(f"/trail/{trail_id}/edit", data={
    "title": "Test Peleaga v2", "date": "2026-06-27", "massif": "Retezat",
    "peak": "Peleaga 2509m", "marcaj": "cruce_albastra", "notes": "Editat.",
}, follow_redirects=True)
assert "Test Peleaga v2" in r.get_data(as_text=True)
print("editare: OK")

# --- corectie manuala de altitudine maxima ---
with app.app_context():
    from app.models import Trail
    gpx_max = db_max = Trail.query.get(trail_id).elev_max_m
r = c.post(f"/trail/{trail_id}/edit", data={
    "title": "Test Peleaga v2", "date": "2026-06-27",
    "elev_max_override": "2509",
}, follow_redirects=True)
html = r.get_data(as_text=True)
assert f"–2509" in html, "corectia de altitudine nu se afiseaza"
assert "corectat manual" in html, "lipseste marcajul de corectie"
with app.app_context():
    from app.models import Trail
    t = Trail.query.get(trail_id)
    assert t.elev_max_override == 2509 and t.elev_max_m == gpx_max, \
        "corectia a atins valoarea calculata din GPX!"
# golirea campului revine la valoarea din GPX
r = c.post(f"/trail/{trail_id}/edit", data={
    "title": "Test Peleaga v2", "date": "2026-06-27", "elev_max_override": "",
}, follow_redirects=True)
html = r.get_data(as_text=True)
assert f"–{gpx_max}" in html and "corectat manual" not in html
print("corectie altitudine maxima (setare + revenire la GPX): OK")

# --- stergere poza ---
r = c.post(f"/photo/{photo_out_id}/delete", follow_redirects=True)
assert "Poze (1)" in r.get_data(as_text=True)
print("stergere poza: OK")

# --- GPX cu prefix XML nedeclarat (ex: gpxtpx: de la tool-uri de merge) ---
bad_ns_gpx = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<gpx version="1.1" creator="GPX Merger" xmlns="http://www.topografix.com/GPX/1/1">'
    '<trk><trkseg>'
    '<trkpt lat="45.4337" lon="22.8938"><ele>1027</ele>'
    '<time>2026-06-13T02:31:26.454Z</time>'
    '<extensions><gpxtpx:TrackPointExtension><gpxtpx:cad>42</gpxtpx:cad>'
    '</gpxtpx:TrackPointExtension></extensions></trkpt>'
    '<trkpt lat="45.4338" lon="22.8939"><ele>1030</ele>'
    '<time>2026-06-13T02:31:40.000Z</time>'
    '<extensions><gpxtpx:TrackPointExtension><gpxtpx:cad>43</gpxtpx:cad>'
    '</gpxtpx:TrackPointExtension></extensions></trkpt>'
    '</trkseg></trk></gpx>'
).encode()
r = c.post(
    "/trail/new",
    data={"title": "Test NS", "date": "2026-06-13",
          "gpx": (io.BytesIO(bad_ns_gpx), "merged.gpx")},
    content_type="multipart/form-data",
    headers={"Accept": "application/json"},
)
assert r.status_code == 200, f"GPX cu prefix nedeclarat respins: {r.get_data(as_text=True)}"
ns_trail_id = r.get_json()["trail_id"]
c.post(f"/trail/{ns_trail_id}/delete", follow_redirects=True)
print("GPX cu prefix XML nedeclarat (reparat automat): OK")

# --- flux nou: upload direct (presign -> PUT -> register) ---
# 1. creare tura prin AJAX (cum face new.html): raspuns JSON cu trail_id
r = c.post(
    "/trail/new",
    data={"title": "Test Direct Upload", "date": "2026-06-27",
          "gpx": (io.BytesIO(gpx), "tura2.gpx")},
    content_type="multipart/form-data",
    headers={"Accept": "application/json"},
)
assert r.status_code == 200, f"creare AJAX esuata: {r.status_code}"
j = r.get_json()
assert j["trail_id"] and j["redirect"], "raspunsul AJAX nu are trail_id/redirect"
t2_id = j["trail_id"]
print("creare tura prin AJAX (JSON): OK")

# 2. presign: originale + variante display pentru 3 poze
r = c.post(f"/trail/{t2_id}/photos/presign", json={
    "files": [{"name": "gps.jpg", "type": "image/jpeg"},
              {"name": "timp_in.jpg", "type": "image/jpeg"},
              {"name": "timp_out.jpg", "type": "image/jpeg"}],
})
assert r.status_code == 200, f"presign esuat: {r.status_code}"
grants = r.get_json()["files"]
assert len(grants) == 3
for g in grants:
    assert g["original_key"].startswith(f"trails/{t2_id}/photos/")
    assert g["display_key"].startswith(f"trails/{t2_id}/photos/")
    assert g["original_put_url"] and g["display_put_url"]
# tip non-imagine respins
r = c.post(f"/trail/{t2_id}/photos/presign",
           json={"files": [{"name": "x.exe", "type": "application/x-msdownload"}]})
assert r.status_code == 400, "presign a acceptat un tip non-imagine"
print("presign (chei + URL-uri PUT, tipuri validate): OK")

# 3. PUT direct in storage (echivalentul local al PUT-ului presemnat R2)
photo_bytes = make_photo(datetime(2026, 6, 27, 12, 0))
for g in grants:
    for url in (g["original_put_url"], g["display_put_url"]):
        r = c.put(url, data=photo_bytes, content_type="image/jpeg")
        assert r.status_code == 204, f"PUT local esuat: {url} -> {r.status_code}"
# cheie in afara formatului generat (alt kind decat photos) -> respinsa
r = c.put("/media-put/trails/999/gpx/x.gpx", data=b"x", content_type="image/jpeg")
assert r.status_code == 404, "PUT local a acceptat o cheie invalida"
print("PUT direct in storage local: OK")

# 4. register: GPS explicit / doar timestamp in fereastra / timestamp in afara
r = c.post(f"/trail/{t2_id}/photos/register", json={"photos": [
    {"original_key": grants[0]["original_key"], "display_key": grants[0]["display_key"],
     "filename": "gps.jpg", "taken_at": "2026:06:27 11:00:00",
     "lat": 45.3702, "lng": 22.8821},
    {"original_key": grants[1]["original_key"], "display_key": grants[1]["display_key"],
     "filename": "timp_in.jpg", "taken_at": "2026:06:27 11:30:00"},
    {"original_key": grants[2]["original_key"], "display_key": grants[2]["display_key"],
     "filename": "timp_out.jpg", "taken_at": "2026:06:27 22:00:00"},
]})
assert r.status_code == 200, f"register esuat: {r.status_code} {r.get_data(as_text=True)}"
assert r.get_json()["added"] == 3
# cheie care nu apartine turei -> respinsa, nimic salvat
r = c.post(f"/trail/{t2_id}/photos/register", json={"photos": [
    {"display_key": f"trails/{trail_id}/photos/furt.jpg"},
]})
assert r.status_code == 400, "register a acceptat o cheie straina"

with app.app_context():
    from app.models import Photo
    ph2 = {p.filename: p for p in Photo.query.filter_by(trail_id=t2_id).all()}
    assert len(ph2) == 3
    p_gps = ph2["gps.jpg"]
    assert p_gps.on_track and abs(p_gps.lat - 45.3702) < 1e-6, "GPS-ul explicit nu a fost pastrat"
    assert p_gps.original_key and p_gps.original_key != p_gps.key
    p_tin = ph2["timp_in.jpg"]
    assert p_tin.on_track and p_tin.lat is not None, "poza cu timestamp in fereastra nu a fost plasata"
    p_tout = ph2["timp_out.jpg"]
    assert not p_tout.on_track and p_tout.lat is None, "poza din afara ferestrei a fost plasata gresit"
    assert p_tin.taken_at.hour == 11 and p_tin.taken_at.minute == 30
print("register (GPS pastrat, potrivire timestamp pe GPX recitit, chei validate): OK")

# 5. pagina detaliu: galerie pe display, lightbox PhotoSwipe cu link Original
html = c.get(f"/trail/{t2_id}").get_data(as_text=True)
assert "Poze (3)" in html and "orig_url" in html and "photoswipe" in html
assert "name: 'original'" in html, "lipseste butonul Original din lightbox"
assert "add-photos-btn" in html, "lipseste butonul de adaugare poze din detaliu"
assert "select-btn" in html and "sel-delete" in html, "lipseste selectia multipla"
print("detaliu cu varianta display + link Original + buton adaugare: OK")

# 5b. stergere in masa: 2 poze proprii + un id strain (ignorat) + un id inexistent
with app.app_context():
    from app.models import Photo
    ph2 = {p.filename: p.id for p in Photo.query.filter_by(trail_id=t2_id).all()}
    foreign_id = Photo.query.filter_by(trail_id=trail_id).first().id
    tin_display = Photo.query.get(ph2["timp_in.jpg"]).key
    st = app.extensions["storage"]
    tin_path = st.path_for(tin_display)
import os as _os
assert _os.path.exists(tin_path)
r = c.post(f"/trail/{t2_id}/photos/delete", json={
    "photo_ids": [ph2["timp_in.jpg"], ph2["timp_out.jpg"], foreign_id, 999999],
})
assert r.status_code == 200, f"stergere in masa esuata: {r.status_code}"
assert r.get_json()["deleted"] == 2, "trebuia sa stearga exact 2 poze"
assert not _os.path.exists(tin_path), "obiectul display nu a fost sters din storage"
with app.app_context():
    from app.models import Photo
    assert Photo.query.filter_by(trail_id=t2_id).count() == 1
    assert Photo.query.get(foreign_id) is not None, "a sters o poza din alta tura!"
assert "Poze (1)" in c.get(f"/trail/{t2_id}").get_data(as_text=True)
# lista goala -> 400
r = c.post(f"/trail/{t2_id}/photos/delete", json={"photo_ids": []})
assert r.status_code == 400
print("stergere in masa (doar pozele turei, storage curatat): OK")

# 6. stergerea turei curata si originalele din storage
import os as _os
with app.app_context():
    st = app.extensions["storage"]
    orig_path = st.path_for(grants[0]["original_key"])
    assert _os.path.exists(orig_path)
r = c.post(f"/trail/{t2_id}/delete", follow_redirects=True)
assert r.status_code == 200
assert not _os.path.exists(orig_path), "originalul nu a fost sters din storage"
print("stergere tura cu originale (storage curatat): OK")

# --- stergere tura ---
r = c.post(f"/trail/{trail_id}/delete", follow_redirects=True)
assert "Nicio tură încă" in r.get_data(as_text=True)
with app.app_context():
    from app.models import Photo, Trail
    assert Trail.query.count() == 0 and Photo.query.count() == 0
print("stergere tura (cascade + storage): OK")

# --- note: scriere, listare, gol respins, stergere, redirect de la adresa veche ---
r = c.post("/note", data={"body": "Muntele nu se grăbește niciodată."},
           follow_redirects=True)
html = r.get_data(as_text=True)
assert r.status_code == 200 and "Muntele nu se grăbește niciodată." in html
assert "1 până acum" in html
r = c.post("/note", data={"body": "   "}, follow_redirects=True)
assert "Nota e goală" in r.get_data(as_text=True), "nota goala trebuia respinsa"
r = c.get("/ganduri")
assert r.status_code == 302 and "/note" in r.headers["Location"], "lipseste redirectul vechi"
with app.app_context():
    from app.models import Thought
    th_id = Thought.query.first().id
r = c.post(f"/note/{th_id}/delete", follow_redirects=True)
assert "Nimic scris încă" in r.get_data(as_text=True)
with app.app_context():
    assert Thought.query.count() == 0
print("note (scriere + gol respins + stergere + redirect): OK")

# --- conturi multiple: inregistrare + izolarea datelor intre useri ---
c.post("/note", data={"body": "Nota lui dumi"})
r = c.post("/trail/new", data={
    "title": "Tura privată", "date": "2026-06-28",
    "gpx": (io.BytesIO(make_gpx()), "tura.gpx"),
}, content_type="multipart/form-data", follow_redirects=True)
assert "Tura privată" in r.get_data(as_text=True)
with app.app_context():
    from app.models import Trail
    private_id = Trail.query.filter_by(title="Tura privată").first().id

c2 = app.test_client()
r = c2.post("/auth/register", data={"username": "ab", "password": "parola123",
                                    "confirm": "parola123"}, follow_redirects=True)
assert "3–32 de caractere" in r.get_data(as_text=True), "user prea scurt acceptat"
r = c2.post("/auth/register", data={"username": "vecinul", "password": "scurt",
                                    "confirm": "scurt"}, follow_redirects=True)
assert "cel puțin 8" in r.get_data(as_text=True), "parola scurta acceptata"
r = c2.post("/auth/register", data={"username": "vecinul", "password": "parola123",
                                    "confirm": "alta_parola"}, follow_redirects=True)
assert "nu se potrivesc" in r.get_data(as_text=True), "parole diferite acceptate"
r = c2.post("/auth/register", data={"username": "DUMI", "password": "parola123",
                                    "confirm": "parola123"}, follow_redirects=True)
assert "există deja" in r.get_data(as_text=True), "duplicat (case-insensitive) acceptat"
r = c2.post("/auth/register", data={"username": "vecinul", "password": "parola123",
                                    "confirm": "parola123"}, follow_redirects=True)
html = r.get_data(as_text=True)
assert "Bun venit" in html and "Nicio tură încă" in html, "inregistrarea a esuat"

# vecinul nu vede nimic din datele lui dumi
r = c2.get("/note")
html = r.get_data(as_text=True)
assert "Nota lui dumi" not in html and "Nimic scris încă" in html
assert c2.get(f"/trail/{private_id}").status_code == 404, "tura straina vizibila"
assert c2.post(f"/trail/{private_id}/delete").status_code == 404, "tura straina stearsa"
r = c2.get("/")
assert "Tura privată" not in r.get_data(as_text=True)

# si invers: dumi nu vede nota vecinului
c2.post("/note", data={"body": "Nota vecinului"})
html = c.get("/note").get_data(as_text=True)
assert "Nota vecinului" not in html and "Nota lui dumi" in html
print("conturi multiple (inregistrare + validari + izolare date): OK")

# --- checklist rucsac: creare, item, bifare (persista), reset, izolare ---
r = c.post("/liste", data={"name": "Rucsac Retezat vara"}, follow_redirects=True)
assert "Rucsac Retezat vara" in r.get_data(as_text=True)
with app.app_context():
    from app.models import Checklist
    cl = Checklist.query.filter_by(name="Rucsac Retezat vara").first()
    list_id = cl.id
    assert cl.user_id is not None
c.post(f"/liste/{list_id}/items", data={"text": "Frontală"})
c.post(f"/liste/{list_id}/items", data={"text": "Pelerină"})
with app.app_context():
    from app.models import ChecklistItem
    items = ChecklistItem.query.filter_by(checklist_id=list_id).order_by(ChecklistItem.position).all()
    assert [i.text for i in items] == ["Frontală", "Pelerină"]
    it_id = items[0].id
# bifare via toggle (AJAX) -> persista
r = c.post(f"/liste/items/{it_id}/toggle")
assert r.get_json()["checked"] is True
with app.app_context():
    from app.models import ChecklistItem
    assert ChecklistItem.query.get(it_id).checked is True
# reset -> toate debifate
c.post(f"/liste/{list_id}/reset")
with app.app_context():
    from app.models import ChecklistItem
    assert all(not i.checked for i in ChecklistItem.query.filter_by(checklist_id=list_id))

# vecinul nu vede/atinge lista lui dumi
assert c2.get("/liste").status_code == 200
assert "Rucsac Retezat vara" not in c2.get("/liste").get_data(as_text=True)
assert c2.post(f"/liste/{list_id}/items", data={"text": "hack"}).status_code == 404
assert c2.post(f"/liste/items/{it_id}/toggle").status_code == 404
assert c2.post(f"/liste/{list_id}/delete").status_code == 404
print("checklist (creare + item + bifare persistenta + reset + izolare): OK")

# --- costuri per tura: adaugare, total, suma invalida respinsa, stergere, izolare ---
c.post(f"/trail/{private_id}/costs", data={"label": "Transport", "amount": "80"})
r = c.post(f"/trail/{private_id}/costs", data={"label": "Cazare", "amount": "120,50"},
           follow_redirects=True)
html = r.get_data(as_text=True)
assert "Transport" in html and "80 lei" in html
assert "120,50 lei" in html
assert "200,50 lei" in html, "totalul costurilor nu apare"   # 80 + 120,50
# suma invalida -> respinsa cu mesaj, fara sa adauge
r = c.post(f"/trail/{private_id}/costs", data={"label": "X", "amount": "abc"},
           follow_redirects=True)
assert "sumă validă" in r.get_data(as_text=True)
with app.app_context():
    from app.models import Cost
    costs = Cost.query.filter_by(trail_id=private_id).all()
    assert len(costs) == 2, f"asteptam 2 costuri, avem {len(costs)}"
    cost_id = costs[0].id
# stergere
c.post(f"/trail/costs/{cost_id}/delete", follow_redirects=True)
with app.app_context():
    from app.models import Cost
    assert Cost.query.filter_by(trail_id=private_id).count() == 1

# vecinul nu poate adauga/sterge costuri pe tura lui dumi
assert c2.post(f"/trail/{private_id}/costs", data={"label": "h", "amount": "1"}).status_code == 404
with app.app_context():
    from app.models import Cost
    other_cost = Cost.query.filter_by(trail_id=private_id).first().id
assert c2.post(f"/trail/costs/{other_cost}/delete").status_code == 404
print("costuri per tura (adaugare + total + validare + stergere + izolare): OK")


# --- insemn de sezon: dedus din data + suprascris manual ---
from app.models import Trail as _T  # noqa: E402
from app.extensions import db as _db  # noqa: E402
r = c.post("/trail/new", data={
    "title": "Sezon test", "date": "2026-01-15",
    "gpx": (io.BytesIO(make_gpx()), "s.gpx"),
}, content_type="multipart/form-data", follow_redirects=True)
html = r.get_data(as_text=True)
assert r.status_code == 200 and "season-iarna" in html, "ianuarie trebuia sa fie iarna"
sid = int(re.search(r"/trail/(\d+)/edit", html).group(1))
r = c.post(f"/trail/{sid}/edit", data={
    "title": "Sezon test", "date": "2026-01-15", "season": "vara",
}, follow_redirects=True)
html = r.get_data(as_text=True)
assert "season-vara" in html and "season-iarna" not in html, "suprascrierea manuala nu merge"
assert "season-vara" in c.get("/").get_data(as_text=True), "lipseste insemnul pe card"
r = c.post(f"/trail/{sid}/edit", data={
    "title": "Sezon test", "date": "2026-07-10", "season": "",
}, follow_redirects=True)
assert "season-vara" in r.get_data(as_text=True), "iulie automat trebuia sa fie vara"
with app.app_context():
    assert _db.session.get(_T, sid).season is None, "Automat trebuie sa salveze NULL"
print("sezon (dedus din data + manual + revenire la automat): OK")


# --- recap anual: pagina + imagini Instagram + zip + izolare ---
import zipfile  # noqa: E402

r = c.get("/recap")
assert r.status_code == 302 and "/recap/" in r.headers["Location"]
r = c.get("/recap/2026")
html = r.get_data(as_text=True)
assert r.status_code == 200 and "Recap 2026" in html and "/recap/2026/1.png" in html
assert "Everest" in html
for fmt, size in (("post", (1080, 1350)), ("story", (1080, 1920))):
    for n in range(1, 6):
        r = c.get(f"/recap/2026/{n}.png?format={fmt}")
        assert r.status_code == 200 and r.mimetype == "image/png", f"slide {n} {fmt}"
        assert Image.open(io.BytesIO(r.data)).size == size, f"dimensiune gresita {fmt}"
assert c.get("/recap/2026/6.png").status_code == 404
assert c.get("/recap/1999/1.png").status_code == 404, "an fara ture -> fara imagini"
assert "Nicio tură" in c.get("/recap/1999").get_data(as_text=True)
r = c.get("/recap/total")
assert r.status_code == 200 and "Recap total" in r.get_data(as_text=True)
assert c.get("/recap/total/3.png?format=story").status_code == 200
r = c.get("/recap/2026.zip")
assert r.status_code == 200 and r.mimetype == "application/zip"
assert len(zipfile.ZipFile(io.BytesIO(r.data)).namelist()) == 5
assert c.get("/recap/abc").status_code == 404
# vecinul nu vede turele lui dumi in recap
assert "Nicio tură" in c2.get("/recap/2026").get_data(as_text=True)
assert c2.get("/recap/2026/1.png").status_code == 404
print("recap anual (pagina + PNG post/story + zip + total + izolare): OK")


# --- expeditii: mai multe GPX-uri, impartirea unui GPX unit, poze pe zile ---
def make_day(start_utc, lat0, n=120, top=2000):
    pts = []
    for i in range(n):
        t = start_utc + timedelta(minutes=i * 3)
        pts.append(f'<trkpt lat="{lat0 + i * 0.0003:.6f}" lon="24.600000"><ele>{1500 + (top - 1500) * i / (n - 1):.1f}</ele>'
                   f'<time>{t.strftime("%Y-%m-%dT%H:%M:%SZ")}</time></trkpt>')
    return "<trkseg>" + "".join(pts) + "</trkseg>"


def wrap(*segs):
    return ('<?xml version="1.0"?><gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">'
            '<trk>' + "".join(segs) + "</trk></gpx>").encode()


D1, D2 = datetime(2026, 8, 16, 7, 0, tzinfo=timezone.utc), datetime(2026, 8, 17, 3, 0, tzinfo=timezone.utc)
seg1, seg2 = make_day(D1, 45.60, top=2300), make_day(D2, 45.636, top=2530)
# merge ca al tool-ului real: orele zilei 2 sunt mutate imediat dupa ziua 1
shifted = wrap(seg1, make_day(D1 + timedelta(hours=6, minutes=10), 45.636, top=2530))
AJ = {"Accept": "application/json"}

r = c.post("/trail/new", data={
    "title": "Moldo", "date": "2026-08-17", "massif": "Făgăraș", "peak": "Moldoveanu",
    "notes": "Notița mea", "gpx": (io.BytesIO(shifted), "unit.gpx"),
    "photos": [(io.BytesIO(make_photo(datetime(2026, 8, 16, 11, 0))), "z1.jpg"),
               (io.BytesIO(make_photo(datetime(2026, 8, 17, 8, 0))), "z2.jpg"),
               (io.BytesIO(make_photo(datetime(2026, 8, 16, 23, 0))), "seara.jpg")],
}, content_type="multipart/form-data", headers=AJ)
mid = r.get_json()["trail_id"]
c.post(f"/trail/{mid}/costs", data={"label": "Benzină", "amount": "100"})
c.post(f"/trail/{mid}/edit", data={"title": "Moldo", "date": "2026-08-17", "massif": "Făgăraș",
                                  "peak": "Moldoveanu", "notes": "Notița mea", "elev_max_override": "2544"})
with app.app_context():
    from app.models import Photo, Trail, Trip
    before = {p.filename: (p.id, p.key) for p in Photo.query.filter_by(trail_id=mid)}
    old_key = _db.session.get(Trail, mid).gpx_key
    old_paths = [app.extensions["storage"].path_for(k) for _, k in before.values()]
    old_km = _db.session.get(Trail, mid).distance_km
    n_trails = Trail.query.count()
assert "Împarte pe zile" in c.get(f"/trail/{mid}").get_data(as_text=True)
assert c.get(f"/trail/{mid}/split").status_code == 200


def split_post(action, *blobs, client=c):
    data = {"action": action}
    if blobs:
        data["gpx"] = [(io.BytesIO(b), f"{i}.gpx") for i, b in enumerate(blobs)]
    return client.post(f"/trail/{mid}/split", data=data, content_type="multipart/form-data")


r = split_post("preview")
assert r.status_code == 400 and "GPX-urile originale" in r.get_json()["error"], "orele mutate: nu are unde taia"
assert split_post("preview", wrap(seg1)).status_code == 400
assert split_post("apply", wrap(seg1), wrap(seg2), client=c2).status_code == 404
# fisierele in ordine inversa: ordinea o dau orele, nu alegerea
r = split_post("preview", wrap(seg2), wrap(seg1))
j = r.get_json()
assert [d["date"] for d in j["days"]] == ["16.08.2026", "17.08.2026"]
assert [d["photos"] for d in j["days"]] == [2, 1] and j["undated"] == 0 and not j["warning"], j
with app.app_context():
    assert Trail.query.count() == n_trails and Trip.query.count() == 0, "preview a modificat DB"
r = split_post("apply", wrap(seg2), wrap(seg1))
assert r.status_code == 200, r.get_data(as_text=True)
trip_url = r.get_json()["redirect"]
assert split_post("apply", wrap(seg1), wrap(seg2)).status_code == 400, "impartita de doua ori"
with app.app_context():
    trip = Trip.query.one()
    trip_id = trip.id
    z1, z2 = trip.days
    z2_id = z2.id
    assert z1.id == mid and z1.notes == "Notița mea" and len(z1.costs) == 1
    assert (z1.date.day, z2.date.day) == (16, 17)
    assert z1.peak is None and z2.peak == "Moldoveanu"
    assert z1.elev_max_override is None and z2.elev_max_display == 2544
    after = {p.filename: p for p in Photo.query.filter(Photo.trail_id.in_([z1.id, z2.id]))}
    assert {k: (p.id, p.key) for k, p in after.items()} == before, "pozele trebuie sa fie aceleasi"
    assert all(_os.path.exists(p) for p in old_paths), "o poza a disparut din storage"
    assert {k: p.trail_id for k, p in after.items()} == {"z1.jpg": mid, "seara.jpg": mid, "z2.jpg": z2_id}
    # z2.jpg: 08:00 local = 05:00 UTC, ora 2 din ziua 2; pe GPX-ul unit cadea in alta parte
    assert after["z2.jpg"].on_track and abs(after["z2.jpg"].lat - (45.636 + 40 * 0.0003)) < 0.0005
    assert trip.source_gpx_key == old_key and _os.path.exists(app.extensions["storage"].path_for(old_key))
    assert 0 <= old_km - trip.distance_km < 1  # dispare doar saltul dintre zile
html = c.get(trip_url).get_data(as_text=True)
for needle in ("Moldo", "2 zile", "Ziua 1", "Ziua 2", "100 lei", "Notița mea", "Poze (3)", "–2544"):
    assert needle in html, f"lipseste din expeditie: {needle}"
assert "ziua 1 din 2" in c.get(f"/trail/{mid}").get_data(as_text=True)
assert c.get(f"/trip/{trip_id}/source.gpx").status_code == 200
html = c.get("/").get_data(as_text=True)
assert html.count(f'href="/trip/{trip_id}"') == 1 and f'href="/trail/{mid}"' not in html
# poza mutata se serveste in continuare de la cheia ei, dar nu altora
z2_key = before["z2.jpg"][1]
assert c.get(f"/media/{z2_key}").status_code == 200 and c2.get(f"/media/{z2_key}").status_code == 404
print("expeditii: impartire tura unita (poze + notite + costuri pastrate): OK")

# mutare manuala a pozelor intre zile
pid = before["seara.jpg"][0]
assert c.post(f"/trail/{mid}/photos/move", json={"photo_ids": [pid], "target_id": z2_id}).get_json()["moved"] == 1
assert c.post(f"/trail/{z2_id}/photos/move", json={"photo_ids": [pid], "target_id": private_id}).status_code == 400
assert c2.post(f"/trail/{z2_id}/photos/move", json={"photo_ids": [pid], "target_id": mid}).status_code == 404
# costuri pe expeditie
c.post(f"/trip/{trip_id}/costs", data={"label": "Cazare", "amount": "50"})
assert "150 lei" in c.get(trip_url).get_data(as_text=True)
with app.app_context():
    from app.models import Cost
    tc = Cost.query.filter_by(trip_id=trip_id).one().id
assert c2.post(f"/trail/costs/{tc}/delete").status_code == 404
for path in ("", "/source.gpx"):
    assert c2.get(f"/trip/{trip_id}{path}").status_code == 404
for path in ("/edit", "/dissolve", "/costs"):
    assert c2.post(f"/trip/{trip_id}{path}").status_code == 404
# recap: expeditia e o singura tura, dar doua zile
from app.recap.stats import compute as _compute  # noqa: E402
with app.app_context():
    tt = Trail.query.filter(Trail.id.in_([mid, z2_id])).all()
    s = _compute(tt)
    assert s["count"] == 1 and s["days"] == 2 and s["massifs"] == [("Făgăraș", 1)]
    assert s["ascent"] == sum(t.ascent_m for t in tt) and s["longest"].title == "Moldo"
assert c.get("/recap/2026/4.png").status_code == 200
# poze urcate pentru toata expeditia
r = c.post(f"/trail/{mid}/photos/register", json={"distribute": True, "photos": [
    {"display_key": f"trails/{mid}/photos/a.jpg", "filename": "a.jpg", "taken_at": "2026:08:17 07:00:00"}]})
with app.app_context():
    p = Photo.query.filter_by(filename="a.jpg").one()
    assert p.trail_id == z2_id and p.on_track
print("expeditii: mutare poze + costuri + recap + izolare: OK")

# legare/dezlegare din Editeaza; desfacerea nu pierde nimic
c.post(f"/trail/{sid}/edit", data={"title": "Sezon test", "date": "2026-07-10", "trip_id": str(trip_id)})
with app.app_context():
    assert _db.session.get(Trail, sid).trip_id == trip_id
c.post(f"/trail/{sid}/edit", data={"title": "Sezon test", "date": "2026-07-10", "trip_id": "new", "trip_name": "Alta"})
with app.app_context():
    alta = Trip.query.filter_by(name="Alta").one()
    assert [t.id for t in alta.days] == [sid]
c.post(f"/trail/{sid}/edit", data={"title": "Sezon test", "date": "2026-07-10", "trip_id": ""})
r = c.post(f"/trip/{trip_id}/dissolve", follow_redirects=True)
assert r.status_code == 200
with app.app_context():
    assert Trip.query.count() == 0, "expeditie goala ramasa"
    assert sum(x.amount_bani for x in Cost.query.filter_by(trail_id=mid)) == 15000
    assert Photo.query.filter(Photo.trail_id.in_([mid, z2_id])).count() == 4
print("expeditii: legare din Editeaza + desfacere: OK")

# tura noua din doua GPX-uri; un GPX cu pauza reala de noapte intreaba intai
r = c.post("/trail/new", data={"title": "Doua", "date": "2026-12-24", "gpx": [
    (io.BytesIO(wrap(seg2)), "b.gpx"), (io.BytesIO(wrap(seg1)), "a.gpx")]},
    content_type="multipart/form-data", headers=AJ)
j = r.get_json()
with app.app_context():
    assert [t.date.day for t in _db.session.get(Trip, j["trip_id"]).days] == [16, 17]
r = c.post("/trail/new", data={"title": "Unit", "date": "2026-08-16",
           "gpx": (io.BytesIO(wrap(seg1, seg2)), "u.gpx")}, content_type="multipart/form-data", headers=AJ)
assert r.get_json()["needs_split"] and len(r.get_json()["days"]) == 2
for choice, is_trip in (("0", False), ("1", True)):
    r = c.post("/trail/new", data={"title": "Unit", "date": "2026-08-16", "split": choice,
               "gpx": (io.BytesIO(wrap(seg1, seg2)), "u.gpx")}, content_type="multipart/form-data", headers=AJ)
    assert bool(r.get_json()["trip_id"]) is is_trip
# stergerea zilelor una cate una curata si expeditia
uid = r.get_json()["trip_id"]
with app.app_context():
    ids = [t.id for t in _db.session.get(Trip, uid).days]
for i in ids:
    assert c.post(f"/trail/{i}/delete", follow_redirects=True).status_code == 200
with app.app_context():
    assert _db.session.get(Trip, uid) is None
print("expeditii: creare din mai multe GPX-uri + pauza de noapte + stergere: OK")


# --- ganduri editabile in pagina + lucruri invatate ---
c.post(f"/trail/{sid}/edit", data={"title": "Sezon test", "date": "2026-07-10", "notes": ""})
html = c.get(f"/trail/{sid}").get_data(as_text=True)
assert 'id="ganduri"' in html and 'id="invatat"' in html, "sectiunile goale trebuie sa apara"
r = c.post(f"/trail/{sid}/notes", json={"notes": "  Linia 1\r\nLinia <2>  "})
assert r.get_json()["notes"] == "Linia 1\nLinia <2>"
assert "Linia &lt;2&gt;" in c.get(f"/trail/{sid}").get_data(as_text=True), "textul trebuie escapat"
assert c.post(f"/trail/{sid}/notes", json={}).status_code == 400, "camp lipsa nu are voie sa stearga"
r = c.post(f"/trail/{sid}/lessons", json={"body": "- Plec mai devreme\n\n2) Colțari ascuțiți\n3 perechi de mănuși <b>"})
assert r.status_code == 200 and r.get_json()["html"].count('class="lesson"') == 3
assert "&lt;b&gt;" in r.get_json()["html"]
assert c.post(f"/trail/{sid}/lessons", json={"body": " \n  \n"}).status_code == 400
with app.app_context():
    from app.models import Lesson
    ls = _db.session.get(Trail, sid).lessons
    assert [x.body for x in ls][:3] == ["Plec mai devreme", "Colțari ascuțiți", "3 perechi de mănuși <b>"]
    l1, l2 = ls[0].id, ls[1].id
html = c.get("/invatate").get_data(as_text=True)
assert "Plec mai devreme" in html and "Sezon test" in html
assert c.post(f"/lesson/{l1}", json={"body": "Plec la 6"}).get_json()["body"] == "Plec la 6"
assert c.post(f"/lesson/{l2}", json={}).status_code == 400
assert c.post(f"/lesson/{l2}", json={"body": ""}).status_code == 200
html = c.get("/invatate").get_data(as_text=True)
assert "Plec la 6" in html and "Colțari ascuțiți" not in html
# izolare intre conturi
assert "Plec la 6" not in c2.get("/invatate").get_data(as_text=True)
assert c2.post(f"/lesson/{l1}", json={"body": "x"}).status_code == 404
assert c2.post(f"/trail/{sid}/lessons", json={"body": "x"}).status_code == 404
assert c2.post(f"/trail/{sid}/notes", json={"notes": "x"}).status_code == 404
# pagina expeditiei; redenumirea nu sterge gandurile
with app.app_context():
    tp = Trip.query.filter_by(name="Doua").one()
    tp_id, day2 = tp.id, tp.days[1].id
assert c2.post(f"/trip/{tp_id}/notes", json={"notes": "x"}).status_code == 404
c.post(f"/trip/{tp_id}/notes", json={"notes": "Gând de expediție"})
c.post(f"/trail/{day2}/lessons", json={"body": "Mai multă apă"})
c.post(f"/trip/{tp_id}/edit", data={"name": "Doua bis"})
html = c.get(f"/trip/{tp_id}").get_data(as_text=True)
assert "Doua bis" in html and "Gând de expediție" in html and "Mai multă apă" in html
c.post(f"/trail/{sid}/delete")
with app.app_context():
    assert _db.session.get(Lesson, l1) is None
print("ganduri + lucruri invatate (editare in pagina, lista comuna, izolare): OK")

print("\nTOATE TESTELE AU TRECUT")
