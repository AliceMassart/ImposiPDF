#!/usr/bin/env python3
import os
import platform
import copy
from tkinter import filedialog, messagebox
import customtkinter as ctk
from customtkinter import CTkImage
from PIL import Image
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter, PageObject

# =====================
#   FORMATS PDF
# =====================

def mm_to_pt(mm):
    return mm * 72 / 25.4

PDF_FORMATS = {
    "A5": (mm_to_pt(148), mm_to_pt(210)),
    "A4": (mm_to_pt(210), mm_to_pt(297)),
    "A3": (mm_to_pt(297), mm_to_pt(420)),
    "A2": (mm_to_pt(420), mm_to_pt(594)),
}

# =====================
#   UTILITAIRES
# =====================

def get_downloads_folder():
    home = os.path.expanduser("~")
    system = platform.system()
    if system == "Windows":
        return os.path.join(home, "Downloads")
    elif system == "Darwin":
        return os.path.join(home, "Downloads")
    elif system == "Linux":
        if os.path.exists(os.path.join(home, "Téléchargements")):
            return os.path.join(home, "Téléchargements")
        return os.path.join(home, "Downloads")
    return home

# =====================
#   IMPOSITION AVEC GESTION CORRECTE DU FOND PERDU
# =====================

def impose_booklet(input_pdf, output_pdf, add_crop_marks=True, bleed_mm=5, output_format="A4"):
    """
    Logique du fond perdu (bleed) :
    ─────────────────────────────────────────────────────────────────────
    • trim_w / trim_h   : format final de la feuille imposée (sans bleed),
                          en mode paysage.
    • bleed              : fond perdu en points (= bleed_mm converti).
    • imposed_width/height : taille réelle de la page PDF générée,
                             agrandie de 2×bleed dans chaque dimension.
    • Le contenu (chaque demi-page du livret) est dimensionné pour remplir
      exactement la moitié du trim (sans compression liée au bleed).
    • Les pages source sont ensuite décalées de `bleed` pour se retrouver
      centrées dans la bleed box.
    • Les crop marks sont tracés sur les bords du trim box (zone de coupe
      réelle), PAS sur les bords de la bleed box.
    ─────────────────────────────────────────────────────────────────────
    """
    if not os.path.exists(input_pdf):
        raise FileNotFoundError(f"Le fichier '{input_pdf}' n'existe pas.")

    # Mapping format utilisateur → format d'une demi-page du livret
    PAGE_MAPPING = {
        "A5": "A5",
        "A4": "A5",
        "A3": "A4",
        "A2": "A3",
    }
    page_format = PAGE_MAPPING.get(output_format, "A5")
    if page_format not in PDF_FORMATS:
        raise ValueError(f"Format interne inconnu : {page_format}")

    bleed = mm_to_pt(bleed_mm)

    # ── Trim box (format de coupe, sans bleed) ──────────────────────────
    # La feuille imposée est en paysage : largeur = grand côté du format.
    trim_w_raw, trim_h_raw = PDF_FORMATS[output_format]
    trim_w = max(trim_w_raw, trim_h_raw)   # paysage : largeur = grand côté
    trim_h = min(trim_w_raw, trim_h_raw)   # paysage : hauteur = petit côté

    # ── Bleed box (taille réelle de la page PDF exportée) ────────────────
    # On ajoute bleed de chaque côté → +2×bleed par dimension.
    imposed_width  = trim_w + 2 * bleed
    imposed_height = trim_h + 2 * bleed

    # ── Zone disponible pour chaque demi-page (dans le trim, pas le bleed) ──
    # Chaque demi-page occupe exactement la moitié du trim en largeur.
    # Le bleed ne réduit PAS cet espace : il est géré par l'agrandissement
    # de la page, pas par la compression du contenu.
    half_trim_w = trim_w / 2
    half_trim_h = trim_h

    # ── Lecture PDF source ───────────────────────────────────────────────
    reader = PdfReader(input_pdf)
    pages = list(reader.pages)
    total_pages = len(pages)
    first_w = float(pages[0].mediabox.width)
    first_h = float(pages[0].mediabox.height)

    for i, page in enumerate(pages[1:], start=2):
        if abs(float(page.mediabox.width) - first_w) > 1 or \
           abs(float(page.mediabox.height) - first_h) > 1:
            raise ValueError(f"Page {i} a un format différent.")

    # Compléter à un multiple de 4
    if total_pages % 4 != 0:
        for _ in range(4 - total_pages % 4):
            pages.append(PageObject.create_blank_page(width=first_w, height=first_h))
        total_pages = len(pages)

    # ── Ordre livret ─────────────────────────────────────────────────────
    imposed_order = []
    for i in range(total_pages // 2):
        if i % 2 == 0:
            imposed_order.append((total_pages - i - 1, i))
        else:
            imposed_order.append((i, total_pages - i - 1))

    writer = PdfWriter()

    for left_idx, right_idx in imposed_order:

        # La page finale inclut le fond perdu de chaque côté
        new_page = PageObject.create_blank_page(
            width=imposed_width,
            height=imposed_height
        )

        # ── Mise à l'échelle du contenu ───────────────────────────────────
        # Le contenu est dimensionné pour remplir exactement la demi-page
        # du trim box. Le bleed n'intervient PAS dans ce calcul.

        left_page = copy.deepcopy(pages[left_idx])
        scale_left = min(
            half_trim_w / float(left_page.mediabox.width),
            half_trim_h / float(left_page.mediabox.height)
        )
        left_page.scale_by(scale_left)

        right_page = copy.deepcopy(pages[right_idx])
        scale_right = min(
            half_trim_w / float(right_page.mediabox.width),
            half_trim_h / float(right_page.mediabox.height)
        )
        right_page.scale_by(scale_right)

        # ── Centrage dans le trim box, puis décalage de `bleed` ──────────
        # On centre d'abord dans le trim (comme si la page était trim_w × trim_h),
        # puis on ajoute `bleed` pour décaler dans la bleed box.
        total_content_w = float(left_page.mediabox.width) + float(right_page.mediabox.width)
        max_content_h   = max(float(left_page.mediabox.height), float(right_page.mediabox.height))

        # Centrage dans le trim + offset bleed
        start_x = (trim_w - total_content_w) / 2 + bleed
        start_y = (trim_h - max_content_h)   / 2 + bleed

        # ── Fusion page gauche ────────────────────────────────────────────
        left_copy = PageObject.create_blank_page(
            width=float(left_page.mediabox.width),
            height=float(left_page.mediabox.height)
        )
        left_copy.merge_page(left_page)
        new_page.merge_translated_page(left_copy, tx=start_x, ty=start_y)

        # ── Fusion page droite ────────────────────────────────────────────
        right_copy = PageObject.create_blank_page(
            width=float(right_page.mediabox.width),
            height=float(right_page.mediabox.height)
        )
        right_copy.merge_page(right_page)
        new_page.merge_translated_page(
            right_copy,
            tx=start_x + float(left_page.mediabox.width),
            ty=start_y
        )

        # ── Traits de coupe ───────────────────────────────────────────────
        # Les crop marks sont tracés sur les bords du TRIM BOX,
        # c'est-à-dire à une distance `bleed` des bords de la bleed box.
        if add_crop_marks:
            from reportlab.pdfgen import canvas
            from reportlab.lib.units import mm
            from io import BytesIO
            from pypdf import PdfReader as RLReader

            packet = BytesIO()
            c = canvas.Canvas(packet, pagesize=(imposed_width, imposed_height))
            c.setLineWidth(0.5)
            mark_len = mm * 5   # longueur des traits de coupe

            # Coordonnées du trim box dans l'espace de la bleed box
            # (coin bas-gauche du trim = (bleed, bleed))
            trim_x0 = bleed
            trim_y0 = bleed
            trim_x1 = bleed + trim_w
            trim_y1 = bleed + trim_h

            # Coordonnées de la page gauche dans le trim
            lx0 = start_x
            ly0 = start_y
            lx1 = start_x + float(left_page.mediabox.width)
            ly1 = start_y + float(left_page.mediabox.height)

            # Coordonnées de la page droite dans le trim
            rx0 = start_x + float(left_page.mediabox.width)
            ry0 = start_y
            rx1 = rx0 + float(right_page.mediabox.width)
            ry1 = ry0 + float(right_page.mediabox.height)

            def draw_corner_marks(c, x, y, dx_mark, dy_mark, dx_border, dy_border, mark_len):
                """
                Trace les deux traits (horizontal + vertical) d'un coin de crop mark.
                - (x, y)           : coin du contenu
                - dx_mark, dy_mark : direction du trait vers l'intérieur du contenu
                - dx_border, dy_border : direction vers le bord de la bleed box
                  (pour prolonger le trait dans le fond perdu)
                """
                # Trait horizontal (longueur mark_len vers l'intérieur)
                c.line(x, y, x + dx_mark * mark_len, y)
                # Trait vertical (longueur mark_len vers l'intérieur)
                c.line(x, y, x, y + dy_mark * mark_len)

            # ── Coins page gauche ─────────────────────────────────────────
            # Bas-gauche
            draw_corner_marks(c, lx0, ly0,  1,  1, -1, -1, mark_len)
            # Bas-droit
            draw_corner_marks(c, lx1, ly0, -1,  1,  1, -1, mark_len)
            # Haut-gauche
            draw_corner_marks(c, lx0, ly1,  1, -1, -1,  1, mark_len)
            # Haut-droit
            draw_corner_marks(c, lx1, ly1, -1, -1,  1,  1, mark_len)

            # ── Coins page droite ─────────────────────────────────────────
            # Bas-gauche
            draw_corner_marks(c, rx0, ry0,  1,  1, -1, -1, mark_len)
            # Bas-droit
            draw_corner_marks(c, rx1, ry0, -1,  1,  1, -1, mark_len)
            # Haut-gauche
            draw_corner_marks(c, rx0, ry1,  1, -1, -1,  1, mark_len)
            # Haut-droit
            draw_corner_marks(c, rx1, ry1, -1, -1,  1,  1, mark_len)

            c.save()
            packet.seek(0)
            overlay = RLReader(packet)
            new_page.merge_page(overlay.pages[0])

        # ── Définir les boîtes PDF (TrimBox / BleedBox) ───────────────────
        # TrimBox = zone de coupe finale (sans bleed)
        new_page.trimbox.lower_left  = (bleed, bleed)
        new_page.trimbox.upper_right = (bleed + trim_w, bleed + trim_h)
        # BleedBox = toute la page (avec fond perdu)
        new_page.bleedbox.lower_left  = (0, 0)
        new_page.bleedbox.upper_right = (imposed_width, imposed_height)

        writer.add_page(new_page)

    with open(output_pdf, "wb") as f:
        writer.write(f)


# =====================
#   INTERFACE UI
# =====================

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

root = ctk.CTk()
root.title("ImposiPDF")
root.geometry("900x650")
root.resizable(False, False)

pdf_var = ctk.StringVar()
output_var = ctk.StringVar()
bleed_var = ctk.StringVar(value="5")
crop_var = ctk.BooleanVar(value=True)
format_var = ctk.StringVar(value="A4")

preview_image = None

placeholder_img = CTkImage(
    light_image=Image.new("RGB", (1, 1), (0, 0, 0)),
    dark_image=Image.new("RGB", (1, 1), (0, 0, 0)),
    size=(1, 1)
)

# -------------------- UI PANEL GAUCHE --------------------
left = ctk.CTkFrame(root, corner_radius=10, fg_color="#1a1a1a")
left.pack(side="left", fill="y", padx=15, pady=15)

ctk.CTkLabel(left, text="PARAMÈTRES", font=("Arial", 20, "bold")).pack(pady=20)
ctk.CTkLabel(left, text="PDF source :").pack(anchor="w", padx=20)
ctk.CTkEntry(left, textvariable=pdf_var, width=240).pack(padx=20, pady=5)
ctk.CTkButton(left, text="Parcourir", command=lambda: choose_file()).pack(pady=5)
ctk.CTkLabel(left, text="Nom du PDF exporté :").pack(anchor="w", padx=20, pady=(20, 0))
ctk.CTkEntry(left, textvariable=output_var, width=240).pack(padx=20, pady=5)
ctk.CTkLabel(left, text="Format de sortie :").pack(anchor="w", padx=20, pady=(20, 0))
ctk.CTkOptionMenu(left, variable=format_var, values=list(PDF_FORMATS.keys())).pack(padx=20, pady=5)
ctk.CTkCheckBox(left, text="Ajouter les traits de coupe", variable=crop_var).pack(pady=15)
ctk.CTkLabel(left, text="Fond perdu (mm) :").pack(anchor="w", padx=20)
ctk.CTkEntry(left, textvariable=bleed_var, width=80).pack(padx=20, pady=5)
ctk.CTkButton(left, text="Imposer et exporter", command=lambda: run_imposition(), height=40).pack(pady=30)

# -------------------- UI PANEL DROIT --------------------
right = ctk.CTkFrame(root, corner_radius=10, fg_color="#0f0f0f")
right.pack(side="right", fill="both", expand=True, padx=15, pady=15)

ctk.CTkLabel(right, text="APERÇU PDF", font=("Arial", 20, "bold")).pack(pady=10)

preview_label = ctk.CTkLabel(
    right,
    text="Aucun PDF sélectionné",
    font=("Arial", 16),
    image=placeholder_img
)
preview_label.pack(pady=20)

# =====================
#   FONCTIONS UI
# =====================

def reset_interface():
    pdf_var.set("")
    output_var.set("")
    bleed_var.set("5")
    crop_var.set(True)
    format_var.set("A4")
    preview_label.configure(image=placeholder_img, text="Aucun PDF sélectionné")

def load_preview(pdf_path):
    global preview_image
    try:
        doc = fitz.open(pdf_path)
        page = doc[0]
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img.thumbnail((300, 400))
        preview_image = CTkImage(light_image=img, dark_image=img, size=img.size)
        preview_label.configure(image=preview_image, text="")
        doc.close()
    except Exception as e:
        preview_label.configure(text=f"Miniature impossible\n{e}")

def choose_file():
    filename = filedialog.askopenfilename(title="Choisir un PDF", filetypes=[("PDF", "*.pdf")])
    pdf_var.set(filename)
    if filename:
        load_preview(filename)

def run_imposition():
    try:
        input_pdf = pdf_var.get()
        out_name = output_var.get().strip()
        if not input_pdf:
            messagebox.showerror("Erreur", "Sélectionne un PDF.")
            return
        if not out_name:
            messagebox.showerror("Erreur", "Entre un nom de fichier.")
            return
        downloads = get_downloads_folder()
        output_pdf = os.path.join(downloads, out_name + ".pdf")
        impose_booklet(
            input_pdf,
            output_pdf,
            add_crop_marks=crop_var.get(),
            bleed_mm=int(bleed_var.get()),
            output_format=format_var.get()
        )
        messagebox.showinfo("Succès", f"PDF généré dans :\n{output_pdf}")
        reset_interface()
    except Exception as e:
        messagebox.showerror("Erreur", str(e))

# =====================
#   LANCEMENT APP
# =====================

root.mainloop()