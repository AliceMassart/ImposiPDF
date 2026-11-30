#!/usr/bin/env python3
import os
import platform
import copy
from tkinter import filedialog, messagebox
import customtkinter as ctk
from customtkinter import CTkImage
from PIL import Image
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter, PageObject, Transformation
from pypdf.generic import RectangleObject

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
#   ROGNAGE D'UNE PAGE SOURCE
# =====================

def normalize_boxes(page):
    """Force CropBox/BleedBox/TrimBox/ArtBox à correspondre exactement à la
    MediaBox. Nécessaire car `PageObject.scale()` de pypdf recalcule ces
    boîtes à partir de leur valeur héritée *après* avoir déjà remplacé la
    MediaBox par sa version mise à l'échelle : une CropBox absente hérite
    alors de la MediaBox déjà réduite et se retrouve mise à l'échelle une
    deuxième fois (facteur au carré), ce qui fait apparaître l'image comme
    rétrécie dans les lecteurs qui respectent la CropBox."""
    mb = RectangleObject(page.mediabox)
    page.cropbox = RectangleObject(mb)
    page.bleedbox = RectangleObject(mb)
    page.trimbox = RectangleObject(mb)
    page.artbox = RectangleObject(mb)
    return page

def crop_source_page(page, crop_pt):
    """Supprime réellement `crop_pt` points sur chacun des 4 côtés de la page
    (translation du contenu + réduction de la MediaBox), avant toute mise en page."""
    if crop_pt <= 0:
        return normalize_boxes(page)
    mb = page.mediabox
    x0, y0 = float(mb.left), float(mb.bottom)
    x1, y1 = float(mb.right), float(mb.top)
    new_w = (x1 - x0) - 2 * crop_pt
    new_h = (y1 - y0) - 2 * crop_pt
    if new_w <= 0 or new_h <= 0:
        raise ValueError("Le rognage est trop grand pour le format des pages source.")
    page.add_transformation(Transformation().translate(-(x0 + crop_pt), -(y0 + crop_pt)))
    page.mediabox = RectangleObject((0, 0, new_w, new_h))
    return normalize_boxes(page)

# =====================
#   IMPOSITION AVEC REDIMENSION PROPORTIONNEL
# =====================

def impose_booklet(input_pdf, output_pdf, add_crop_marks=True, bleed_mm=5, crop_mm=0, output_format="A4", first_page_right=True):
    if not os.path.exists(input_pdf):
        raise FileNotFoundError(f"Le fichier '{input_pdf}' n'existe pas.")

    if output_format not in PDF_FORMATS:
        raise ValueError(f"Format de sortie inconnu : {output_format}")

    bleed = mm_to_pt(bleed_mm)
    crop_pt = mm_to_pt(crop_mm)

    # La page exportée a EXACTEMENT la taille du format choisi (paysage).
    target_w, target_h = PDF_FORMATS[output_format]
    imposed_width = max(target_w, target_h)
    imposed_height = min(target_w, target_h)

    # Chaque image est mise à l'échelle pour remplir toute sa demi-page
    # (sans réduction pour le fond perdu : l'image va jusqu'au bord de la
    # feuille). Le fond perdu n'est qu'un repère de coupe ajouté par-dessus,
    # indépendamment de l'image. Pour retirer une bordure de l'image
    # elle-même, voir `crop_mm`.
    usable_w = imposed_width / 2
    usable_h = imposed_height

    # Lecture PDF source
    reader = PdfReader(input_pdf)
    pages = list(reader.pages)
    total_pages = len(pages)
    first_w, first_h = float(pages[0].mediabox.width), float(pages[0].mediabox.height)

    for i, page in enumerate(pages[1:], start=2):
        if abs(float(page.mediabox.width) - first_w) > 1 or abs(float(page.mediabox.height) - first_h) > 1:
            raise ValueError(f"Page {i} a un format différent.")

    # Compléter à un multiple de 4
    if total_pages % 4 != 0:
        for _ in range(4 - total_pages % 4):
            pages.append(PageObject.create_blank_page(width=first_w, height=first_h))
        total_pages = len(pages)

    # Ordre livret
    imposed_order = []
    for i in range(total_pages // 2):
        if i % 2 == 0:
            imposed_order.append((total_pages - i - 1, i))
        else:
            imposed_order.append((i, total_pages - i - 1))

    # Par défaut, la page 1 (couverture) tombe à droite du premier feuillet,
    # comme pour un livret classique. Si on veut la page 1 à gauche, on
    # inverse simplement gauche/droite sur tous les feuillets.
    if not first_page_right:
        imposed_order = [(r, l) for l, r in imposed_order]

    writer = PdfWriter()

    # Création pages imposées
    for left_idx, right_idx in imposed_order:
        new_page = PageObject.create_blank_page(width=imposed_width, height=imposed_height)

        # ---- Page gauche ----
        left_page = crop_source_page(copy.deepcopy(pages[left_idx]), crop_pt)
        scale_left = min(usable_w / float(left_page.mediabox.width), usable_h / float(left_page.mediabox.height))
        left_page.scale_by(scale_left)
        normalize_boxes(left_page)

        # ---- Page droite ----
        right_page = crop_source_page(copy.deepcopy(pages[right_idx]), crop_pt)
        scale_right = min(usable_w / float(right_page.mediabox.width), usable_h / float(right_page.mediabox.height))
        right_page.scale_by(scale_right)
        normalize_boxes(right_page)

        # Centrage des 2 pages collées sur la page (taille fixe = format choisi)
        total_content_width = float(left_page.mediabox.width) + float(right_page.mediabox.width)
        max_content_height = max(float(left_page.mediabox.height), float(right_page.mediabox.height))
        start_x = (imposed_width - total_content_width) / 2
        start_y = (imposed_height - max_content_height) / 2

        # Position gauche
        left_copy = PageObject.create_blank_page(width=float(left_page.mediabox.width), height=float(left_page.mediabox.height))
        left_copy.merge_page(left_page)
        new_page.merge_translated_page(left_copy, tx=start_x, ty=start_y)

        # Position droite
        right_copy = PageObject.create_blank_page(width=float(right_page.mediabox.width), height=float(right_page.mediabox.height))
        right_copy.merge_page(right_page)
        new_page.merge_translated_page(right_copy, tx=start_x + float(left_page.mediabox.width), ty=start_y)

        # ---- Traits de coupe ----
        # Les traits marquent la ligne de coupe finale (fond perdu en retrait
        # du bord de la feuille), indépendamment de l'image : ils sont posés
        # par-dessus, même si l'image les recouvre entièrement.
        if add_crop_marks:
            from reportlab.pdfgen import canvas
            from reportlab.lib.units import mm
            from io import BytesIO
            from pypdf import PdfReader as RLReader

            packet = BytesIO()
            c = canvas.Canvas(packet, pagesize=(imposed_width, imposed_height))
            c.setLineWidth(0.5)
            mark_len = mm * 5

            # Page gauche (pas de fond perdu côté reliure/pli)
            lx0, ly0 = bleed, bleed
            lx1, ly1 = imposed_width / 2, imposed_height - bleed
            c.line(lx0, ly0, lx0 + mark_len, ly0)
            c.line(lx0, ly0, lx0, ly0 + mark_len)
            c.line(lx1, ly0, lx1 - mark_len, ly0)
            c.line(lx0, ly1, lx0 + mark_len, ly1)
            c.line(lx0, ly1, lx0, ly1 - mark_len)
            c.line(lx1, ly1, lx1 - mark_len, ly1)

            # Page droite (pas de fond perdu côté reliure/pli)
            rx0, ry0 = imposed_width / 2, bleed
            rx1, ry1 = imposed_width - bleed, imposed_height - bleed
            c.line(rx0, ry0, rx0 + mark_len, ry0)
            c.line(rx1, ry0, rx1 - mark_len, ry0)
            c.line(rx1, ry0, rx1, ry0 + mark_len)
            c.line(rx0, ry1, rx0 + mark_len, ry1)
            c.line(rx1, ry1, rx1 - mark_len, ry1)
            c.line(rx1, ry1, rx1, ry1 - mark_len)

            c.save()
            packet.seek(0)
            overlay = RLReader(packet)
            new_page.merge_page(overlay.pages[0])

        writer.add_page(new_page)

    # Export PDF final
    with open(output_pdf, "wb") as f:
        writer.write(f)

# =====================
#   INTERFACE UI
# =====================

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

root = ctk.CTk()
root.title("ImposiPDF")
root.geometry("1050x820")
root.minsize(950, 720)
root.resizable(True, True)

pdf_var = ctk.StringVar()
output_var = ctk.StringVar()
bleed_var = ctk.StringVar(value="5")
crop_var = ctk.BooleanVar(value=True)
rogner_var = ctk.StringVar(value="0")
format_var = ctk.StringVar(value="A4")

preview_image = None

# Créer un placeholder transparent (1x1 px) pour initialiser le label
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
ctk.CTkLabel(left, text="Rogner chaque image (mm) :").pack(anchor="w", padx=20, pady=(20, 0))
ctk.CTkEntry(left, textvariable=rogner_var, width=80).pack(padx=20, pady=5)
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

# -------------------- NAVIGATION DE L'APERÇU --------------------
nav_frame = ctk.CTkFrame(right, fg_color="transparent")
nav_frame.pack(pady=(0, 5))

prev_button = ctk.CTkButton(nav_frame, text="◀", width=40, command=lambda: go_to_page(current_page_var.get() - 1))
prev_button.pack(side="left", padx=5)

page_label = ctk.CTkLabel(nav_frame, text="Page 0 / 0", font=("Arial", 14))
page_label.pack(side="left", padx=10)

next_button = ctk.CTkButton(nav_frame, text="▶", width=40, command=lambda: go_to_page(current_page_var.get() + 1))
next_button.pack(side="left", padx=5)

page_slider = ctk.CTkSlider(right, from_=1, to=2, number_of_steps=1, command=lambda v: go_to_page(round(v)))
page_slider.pack(padx=40, pady=(0, 15), fill="x")
page_slider.set(1)
page_slider.configure(state="disabled")

# =====================
#   FONCTIONS UI
# =====================

current_page_var = ctk.IntVar(value=1)
preview_page_count = 1

def configure_page_slider(count):
    """Met à jour les bornes du slider. CTkSlider plante si from_==to, donc on
    garde toujours un intervalle non nul, et on le désactive s'il n'y a qu'une page."""
    page_slider.configure(from_=1, to=max(count, 2), number_of_steps=max(count - 1, 1))
    page_slider.set(1)
    page_slider.configure(state="normal" if count > 1 else "disabled")

def reset_interface():
    global preview_page_count
    pdf_var.set("")
    output_var.set("")
    bleed_var.set("5")
    crop_var.set(True)
    rogner_var.set("0")
    format_var.set("A4")
    preview_page_count = 1
    current_page_var.set(1)
    page_label.configure(text="Page 0 / 0")
    configure_page_slider(1)
    preview_label.configure(image=placeholder_img, text="Aucun PDF sélectionné")

def get_rogner_pt():
    """Lit le champ 'Rogner chaque image' ; retourne 0 si la valeur est invalide."""
    try:
        value = float(rogner_var.get().strip().replace(",", "."))
    except ValueError:
        return 0.0
    return mm_to_pt(max(value, 0))

def load_preview(pdf_path, page_index=0):
    global preview_image
    try:
        doc = fitz.open(pdf_path)
        page_index = max(0, min(page_index, len(doc) - 1))
        page = doc[page_index]
        crop_pt = get_rogner_pt()
        if crop_pt > 0:
            mb = page.mediabox
            new_w = mb.width - 2 * crop_pt
            new_h = mb.height - 2 * crop_pt
            if new_w > 0 and new_h > 0:
                page.set_cropbox(fitz.Rect(mb.x0 + crop_pt, mb.y0 + crop_pt, mb.x1 - crop_pt, mb.y1 - crop_pt))
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img.thumbnail((300, 400))
        preview_image = CTkImage(light_image=img, dark_image=img, size=img.size)
        preview_label.configure(image=preview_image, text="")
        doc.close()
    except Exception as e:
        preview_label.configure(text=f"Miniature impossible\n{e}")

def go_to_page(page_number):
    if not pdf_var.get() or preview_page_count < 1:
        return
    page_number = max(1, min(int(page_number), preview_page_count))
    current_page_var.set(page_number)
    page_label.configure(text=f"Page {page_number} / {preview_page_count}")
    page_slider.set(page_number)
    load_preview(pdf_var.get(), page_number - 1)

def refresh_preview(*_args):
    if pdf_var.get():
        load_preview(pdf_var.get(), current_page_var.get() - 1)

def choose_file():
    global preview_page_count
    filename = filedialog.askopenfilename(title="Choisir un PDF", filetypes=[("PDF", "*.pdf")])
    if not filename:
        return
    pdf_var.set(filename)
    try:
        doc = fitz.open(filename)
        preview_page_count = len(doc)
        doc.close()
    except Exception:
        preview_page_count = 1
    configure_page_slider(preview_page_count)
    go_to_page(1)

rogner_var.trace_add("write", refresh_preview)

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
        try:
            bleed_value = float(bleed_var.get().strip().replace(",", "."))
        except ValueError:
            messagebox.showerror("Erreur", "Le fond perdu doit être un nombre (ex : 5 ou 2.5).")
            return
        if bleed_value < 0:
            messagebox.showerror("Erreur", "Le fond perdu ne peut pas être négatif.")
            return
        try:
            rogner_value = float(rogner_var.get().strip().replace(",", "."))
        except ValueError:
            messagebox.showerror("Erreur", "Le rognage doit être un nombre (ex : 5 ou 2.5).")
            return
        if rogner_value < 0:
            messagebox.showerror("Erreur", "Le rognage ne peut pas être négatif.")
            return
        downloads = get_downloads_folder()
        output_pdf = os.path.join(downloads, out_name + ".pdf")
        impose_booklet(
            input_pdf,
            output_pdf,
            add_crop_marks=crop_var.get(),
            bleed_mm=bleed_value,
            crop_mm=rogner_value,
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
