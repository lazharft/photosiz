import io
import os
from flask import Flask, render_template, request, send_file, jsonify
from PIL import Image, ImageFilter, ImageOps
from rembg import remove, new_session

# تحديد مجلد الكاش لنموذج u2netp
os.environ["U2NET_HOME"] = os.path.expanduser("~/.u2net")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # حد أقصى 20 ميجابايت

SUPPORTED_FORMATS = {
    "png": ("PNG", "image/png", "png"),
    "jpg": ("JPEG", "image/jpeg", "jpg"),
    "webp": ("WEBP", "image/webp", "webp"),
    "bmp": ("BMP", "image/bmp", "bmp"),
    "tiff": ("TIFF", "image/tiff", "tiff"),
    "gif": ("GIF", "image/gif", "gif"),
    "ico": ("ICO", "image/x-icon", "ico"),
    "pdf": ("PDF", "application/pdf", "pdf"),
}

# تحميل جلسة u2netp الخفيفة مرة واحدة عند أول طلب (لتجنب توقف الخادم عند البدء)
BG_SESSION = None


def get_bg_session():
    global BG_SESSION
    if BG_SESSION is None:
        BG_SESSION = new_session("u2netp")
    return BG_SESSION


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/process", methods=["POST"])
def process_image():
    if "image" not in request.files:
        return jsonify({"error": "لم يتم رفع أي صورة"}), 400

    file = request.files["image"]
    if file.filename == "":
        return jsonify({"error": "لم يتم اختيار ملف"}), 400

    action = request.form.get("action", "compress")
    quality = int(request.form.get("quality", 65))
    width = request.form.get("width", "").strip()
    height = request.form.get("height", "").strip()
    target_format = request.form.get("format", "png").lower()

    try:
        raw_bytes = file.read()

        # 1. مسح الخلفية بالذكاء الاصطناعي (نموذج u2netp السريع)
        if action == "remove_bg":
            img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
            img.thumbnail((1280, 1280), Image.Resampling.LANCZOS)

            in_buf = io.BytesIO()
            img.save(in_buf, format="PNG")

            output_bytes = remove(in_buf.getvalue(), session=get_bg_session())
            out_buf = io.BytesIO(output_bytes)
            out_buf.seek(0)
            return send_file(
                out_buf,
                mimetype="image/png",
                as_attachment=False,
                download_name="no_background.png",
            )

        img = Image.open(io.BytesIO(raw_bytes))
        buf = io.BytesIO()

        # 2. تحويل الصيغة
        if action == "convert":
            if target_format not in SUPPORTED_FORMATS:
                return jsonify({"error": "صيغة غير مدعومة"}), 400

            pil_fmt, mime, ext = SUPPORTED_FORMATS[target_format]

            if target_format in ("jpg", "bmp", "pdf") and img.mode in ("RGBA", "P", "LA"):
                img = img.convert("RGB")
            elif target_format == "ico":
                img.thumbnail((256, 256))
                img = img.convert("RGBA")

            save_kwargs = {"quality": quality} if target_format in ("jpg", "webp") else {}
            img.save(buf, format=pil_fmt, **save_kwargs)
            buf.seek(0)
            return send_file(
                buf,
                mimetype=mime,
                as_attachment=False,
                download_name=f"converted.{ext}",
            )

        # 3. ضغط الصورة (JPEG)
        elif action == "compress":
            img.convert("RGB").save(buf, format="JPEG", optimize=True, quality=quality)
            mimetype, filename = "image/jpeg", "compressed.jpg"

        # 4. فك الضغط / حفظ بدون فقدان جودة (PNG)
        elif action == "decompress":
            img.save(buf, format="PNG", compress_level=0)
            mimetype, filename = "image/png", "lossless.png"

        # 5. تغيير الأبعاد (Resize)
        elif action == "resize":
            if not width.isdigit() or not height.isdigit():
                return jsonify({"error": "يرجى إدخال أرقام صحيحة للطول والعرض"}), 400
            w, h = int(width), int(height)
            if w <= 0 or h <= 0:
                return jsonify({"error": "الأبعاد يجب أن تكون أكبر من صفر"}), 400
            img.resize((w, h), Image.Resampling.LANCZOS).save(buf, format="PNG")
            mimetype, filename = "image/png", f"resized_{w}x{h}.png"

        # 6. الفلاتر والتدوير
        elif action == "bw":
            ImageOps.grayscale(img).save(buf, format="PNG")
            mimetype, filename = "image/png", "black_white.png"

        elif action == "blur":
            img.filter(ImageFilter.GaussianBlur(radius=3)).save(buf, format="PNG")
            mimetype, filename = "image/png", "blurred.png"

        elif action == "sharpen":
            img.filter(ImageFilter.SHARPEN).save(buf, format="PNG")
            mimetype, filename = "image/png", "sharpened.png"

        elif action == "rotate":
            img.rotate(-90, expand=True).save(buf, format="PNG")
            mimetype, filename = "image/png", "rotated.png"

        elif action == "flip":
            ImageOps.mirror(img).save(buf, format="PNG")
            mimetype, filename = "image/png", "flipped.png"

        else:
            return jsonify({"error": "عملية غير مدعومة"}), 400

        buf.seek(0)
        return send_file(buf, mimetype=mimetype, as_attachment=False, download_name=filename)

    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)