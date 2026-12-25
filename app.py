import os
import re
import math
import requests
import pandas as pd
from flask import Flask, Response, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)

df = pd.read_csv(os.path.join(BASE_DIR, "data", "clean_artworks.csv"))
PER_PAGE = 24
COLS = ["id", "title", "artist_title", "place_of_origin", "date_start", "image_id"]


@app.after_request
def add_cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


def top(series, n=10):
    s = series[series.notna() & (series != "Unknown")].value_counts().head(n)
    return {"labels": [str(x) for x in s.index], "values": [int(v) for v in s.values]}


def century_counts():
    d = df["date_start"].dropna()
    d = d[(d >= 1000) & (d <= 2025)]
    c = (d // 100 * 100).astype(int).value_counts().sort_index()
    return {"labels": [f"{k}s" for k in c.index], "values": [int(v) for v in c.values]}


def records(frame):
    sub = frame[COLS]
    return sub.astype(object).where(sub.notna(), None).to_dict("records")


@app.route("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/api/summary")
def api_summary():
    known = df["place_of_origin"][df["place_of_origin"] != "Unknown"]
    years = df["date_start"].dropna()
    return jsonify({
        "stats": {
            "total": int(len(df)),
            "countries": int(known.nunique()),
            "artists": int(df["artist_title"][df["artist_title"] != "Unknown"].nunique()),
            "span": f"{int(years.min())}-{int(years.max())}" if len(years) else "N/A",
        },
        "charts": {
            "countries": top(df["place_of_origin"]),
            "centuries": century_counts(),
            "departments": top(df["department_title"]),
            "artists": top(df["artist_title"]),
        },
        "countries": list(known.value_counts().head(40).index),
    })


@app.route("/api/featured")
def api_featured():
    with_img = df[df["image_id"].notna()]
    return jsonify(records(with_img.sample(1))[0])


@app.route("/api/artworks")
def api_artworks():
    q = request.args.get("q", "").strip()
    country = request.args.get("country", "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1

    view = df[df["image_id"].notna()]
    if q:
        mask = (
            view["title"].str.contains(q, case=False, na=False, regex=False)
            | view["artist_title"].str.contains(q, case=False, na=False, regex=False)
        )
        view = view[mask]
    if country:
        view = view[view["place_of_origin"] == country]

    total = int(len(view))
    pages = max(1, math.ceil(total / PER_PAGE))
    page = min(page, pages)
    chunk = view.iloc[(page - 1) * PER_PAGE: page * PER_PAGE]
    return jsonify({"items": records(chunk), "total": total, "page": page, "pages": pages})


@app.route("/api/report")
def api_report():
    try:
        with open(os.path.join(BASE_DIR, "data", "eda_report.txt"), encoding="utf-8") as f:
            report = f.read()
    except FileNotFoundError:
        report = "EDA report not found."
    try:
        files = sorted(f for f in os.listdir(os.path.join(BASE_DIR, "data", "charts")) if f.endswith(".png"))
    except FileNotFoundError:
        files = []
    return jsonify({"report": report, "charts": files})


@app.route("/charts/<name>")
def chart(name):
    return send_from_directory(os.path.join(BASE_DIR, "data", "charts"), name)


@app.route("/img/<image_id>")
def img(image_id):
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", image_id):
        return Response(status=404)

    url = f"https://www.artic.edu/iiif/2/{image_id}/full/843,/0/default.jpg"
    try:
        r = requests.get(
            url,
            headers={"User-Agent": "the_provenance-student-project/1.0"},
            timeout=8,
        )
        if r.status_code == 200:
            return Response(
                r.content,
                mimetype="image/jpeg",
                headers={"Cache-Control": "public, max-age=86400"},
            )
    except requests.RequestException:
        pass

    return Response(status=404)