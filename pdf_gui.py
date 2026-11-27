import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
import fitz  # PyMuPDF
import re
import os
import sys
from typing import List, Tuple, Dict
import requests
import json
import threading
from collections import defaultdict
import datetime
import random
import webbrowser
import subprocess
import time
from types import SimpleNamespace

XOBJECT_ENTRY_PATTERN = re.compile(r'/([^\s/<>()\[\]{}%]+)\s+(\d+)\s+0\s+R')
XOBJECT_DO_PATTERN = re.compile(r'/([^\s/<>()\[\]{}%]+)\s+Do\b')
MAX_LISTED_PAGES = 20
PROGRESS_EVERY_STEPS = 10
UI_FONTS = ('Segoe UI', 'Helvetica Neue', 'Arial', 'DejaVu Sans')
MONO_FONTS = ('Consolas', 'Menlo', 'DejaVu Sans Mono', 'Courier New')

class WindowsStylePDFProcessor:
    def __init__(self, root):
        self.root = root
        self.root.title("Shiprocket Label Processor")
        self.root.resizable(True, True)
        
        self.config_file = "config.json"
        self.shiprocket_config = self.load_config()
        
        self.setup_theme()
        
        # Variables
        self.input_file_path = tk.StringVar()
        self.output_file_path = tk.StringVar()
        self.default_output_dir = tk.StringVar(value=self.get_default_output_dir("label_processor"))
        self.st_default_output_dir = tk.StringVar(value=self.get_default_output_dir("st_courier"))
        self.delhivery_default_output_dir = tk.StringVar(value=self.get_default_output_dir("delhivery_direct"))
        # Toggle for 4x4 label (crop bottom 50mm)
        self.is_4x4_var = tk.BooleanVar(value=False)
        self.processor_pages = {}
        
        # SKU to product name mapping
        self.sku_map = {
            "TN0001": "OIL",
            "TS-NLT5-CZ47": "OIL",
            "TN0002": "Potli", 
            "84-HNM4-WOND": "Potli",
            "TN003": "Rollon",
            "43522344878158": "Varico",
            "TN0005": "Varico"
        }
        
        # Pre-compile regex patterns for better performance
        self.sku_pattern = re.compile(r'SKU:\s*([\w\-]+)', re.IGNORECASE)
        self.qty_pattern = re.compile(r'(\d+)')
        
        # Define group order as class variable for reuse
        self.group_order = [
            'OIL', 'OILX2', 'OILX3', 'OILX4',
            'POTLI', 'POTLIX2', 'POTLIX3', 'POTLIX4',
            'ROLLON', 'ROLLONX2', 'ROLLONX3', 'ROLLONX4'
        ]
        
        self.setup_ui()

    def load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    return json.load(f)
            except:
                pass
        return {"email": "", "password": "", "token": "", "shopify_url": "", "shopify_token": ""}

    def save_config(self):
        with open(self.config_file, 'w') as f:
            json.dump(self.shiprocket_config, f)

    def get_default_output_dir(self, tab_name):
        """Return and create a tab-specific default output folder under Documents."""
        documents_dir = os.path.join(os.path.expanduser("~"), "Documents")
        output_dir = os.path.join(documents_dir, "Shiprocket Label Processor", tab_name)
        os.makedirs(output_dir, exist_ok=True)
        return output_dir

    def browse_default_output_folder(self, folder_var):
        """Open a folder picker and save the chosen folder to the provided StringVar."""
        folder_path = filedialog.askdirectory(
            title="Select Default Output Folder",
            initialdir=folder_var.get() or os.path.join(os.path.expanduser("~"), "Documents")
        )
        if folder_path:
            folder_var.set(folder_path)

    def set_default_output_path(self, source_path, output_var, folder_var, fallback_dir_name, suffix):
        """Set the output file path using the chosen per-tab default folder."""
        output_dir = folder_var.get().strip() if folder_var.get() else ""
        if not output_dir or not os.path.isdir(output_dir):
            output_dir = self.get_default_output_dir(fallback_dir_name)
        os.makedirs(output_dir, exist_ok=True)
        folder_var.set(output_dir)

        base_name = os.path.splitext(os.path.basename(source_path))[0]
        output_var.set(os.path.join(output_dir, f"{base_name}{suffix}.pdf"))

    def setup_theme(self):
        """Apply one fixed light theme so every OS and system dark mode looks the same."""
        self.colors = {
            'bg': '#F3F5F1',
            'surface': '#FFFFFF',
            'border': '#D9DFD8',
            'text': '#1F2A24',
            'muted': '#5F6C64',
            'accent': '#3F5247',
            'accent_hover': '#324138',
            'accent_soft': '#E6ECE7',
            'button_hover': '#D5DED7',
            'sidebar': '#2F3E35',
            'sidebar_hover': '#3B4C42',
            'sidebar_active': '#4A5E52',
            'sidebar_text': '#DCE5DF',
            'disabled': '#B8C2BB',
        }
        self.status_colors = {
            'idle': ('#ECEFEA', '#46524B'),
            'working': ('#E2EDF7', '#1A4F80'),
            'success': ('#E0F1E5', '#1B5A34'),
            'warning': ('#FCF0D5', '#7A5200'),
            'error': ('#FBE5E2', '#8E2A22'),
        }

        families = set(tkfont.families(self.root))
        ui_font = next((f for f in UI_FONTS if f in families), 'TkDefaultFont')
        mono_font = next((f for f in MONO_FONTS if f in families), 'TkFixedFont')
        self.fonts = {
            'title': (ui_font, 18, 'bold'),
            'number': (ui_font, 18, 'bold'),
            'heading': (ui_font, 11, 'bold'),
            'strong': (ui_font, 10, 'bold'),
            'body': (ui_font, 10),
            'small': (ui_font, 9),
            'mono': (mono_font, 9),
        }

        c = self.colors
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('.', background=c['bg'], foreground=c['text'], font=self.fonts['body'])

        style.configure('TButton', background=c['accent_soft'], foreground=c['text'], bordercolor=c['accent_soft'],
                        lightcolor=c['accent_soft'], darkcolor=c['accent_soft'], padding=(12, 7), relief='flat')
        style.map('TButton',
                  background=[('disabled', c['bg']), ('active', c['button_hover'])],
                  foreground=[('disabled', c['disabled'])],
                  bordercolor=[('disabled', c['bg']), ('active', c['button_hover'])],
                  lightcolor=[('disabled', c['bg']), ('active', c['button_hover'])],
                  darkcolor=[('disabled', c['bg']), ('active', c['button_hover'])])

        style.configure('Accent.TButton', background=c['accent'], foreground='#FFFFFF', bordercolor=c['accent'],
                        lightcolor=c['accent'], darkcolor=c['accent'], font=self.fonts['strong'], padding=(22, 9))
        style.map('Accent.TButton',
                  background=[('disabled', c['disabled']), ('active', c['accent_hover'])],
                  foreground=[('disabled', '#FFFFFF')],
                  bordercolor=[('disabled', c['disabled']), ('active', c['accent_hover'])],
                  lightcolor=[('disabled', c['disabled']), ('active', c['accent_hover'])],
                  darkcolor=[('disabled', c['disabled']), ('active', c['accent_hover'])])

        style.configure('Link.TButton', background=c['bg'], foreground=c['accent'], bordercolor=c['bg'],
                        lightcolor=c['bg'], darkcolor=c['bg'], padding=(0, 4), font=self.fonts['small'])
        style.map('Link.TButton',
                  background=[('active', c['bg'])],
                  lightcolor=[('active', c['bg'])],
                  darkcolor=[('active', c['bg'])],
                  foreground=[('active', c['accent_hover'])])

        style.configure('TEntry', fieldbackground=c['surface'], foreground=c['text'], bordercolor=c['border'],
                        lightcolor=c['border'], darkcolor=c['border'], insertcolor=c['text'], padding=6)
        style.map('TEntry',
                  fieldbackground=[('readonly', c['bg'])],
                  lightcolor=[('focus', c['accent'])],
                  bordercolor=[('focus', c['accent'])])

        style.configure('TCheckbutton', background=c['bg'], foreground=c['text'], indicatorcolor=c['surface'])
        style.map('TCheckbutton',
                  background=[('active', c['bg'])],
                  indicatorcolor=[('selected', c['accent'])])

        style.configure('Horizontal.TProgressbar', background=c['accent'], troughcolor=c['accent_soft'],
                        bordercolor=c['accent_soft'], lightcolor=c['accent'], darkcolor=c['accent'], thickness=8)

        style.configure('Treeview', background=c['surface'], fieldbackground=c['surface'], foreground=c['text'],
                        bordercolor=c['border'], lightcolor=c['surface'], darkcolor=c['surface'], rowheight=28)
        style.map('Treeview', background=[('selected', c['accent'])], foreground=[('selected', '#FFFFFF')])
        style.configure('Treeview.Heading', background=c['accent_soft'], foreground=c['text'], relief='flat',
                        font=self.fonts['strong'], padding=(3, 6))
        style.map('Treeview.Heading', background=[('active', c['accent_soft'])])

        style.configure('Vertical.TScrollbar', background=c['border'], troughcolor=c['surface'],
                        bordercolor=c['surface'], lightcolor=c['border'], darkcolor=c['border'],
                        arrowcolor=c['muted'])

        self.root.configure(bg=c['bg'])

    def make_label(self, parent, text="", font='body', fg='text', bg='surface', **kwargs):
        return tk.Label(parent, text=text, font=self.fonts[font], fg=self.colors[fg], bg=self.colors[bg], **kwargs)

    def make_card(self, parent, title=None):
        """Create a bordered white panel and return the frame to place content in."""
        outer = tk.Frame(parent, bg=self.colors['surface'], highlightthickness=1,
                         highlightbackground=self.colors['border'])
        inner = tk.Frame(outer, bg=self.colors['surface'])
        inner.pack(fill='both', expand=True, padx=16, pady=14)
        if title:
            self.make_label(inner, title, font='heading').pack(anchor='w', pady=(0, 10))
        inner.outer = outer
        return inner

    def make_text_area(self, parent, **kwargs):
        c = self.colors
        return tk.Text(parent, bg=c['surface'], fg=c['text'], insertbackground=c['text'],
                       relief='flat', highlightthickness=1, highlightbackground=c['border'],
                       highlightcolor=c['accent'], padx=8, pady=6, **kwargs)

    def make_page_header(self, parent, title, subtitle):
        header = tk.Frame(parent, bg=self.colors['bg'])
        header.pack(fill='x', pady=(0, 12))
        self.make_label(header, title, font='title', bg='bg').pack(anchor='w')
        self.make_label(header, subtitle, font='body', fg='muted', bg='bg').pack(anchor='w', pady=(2, 0))
        return header

    def setup_ui(self):
        c = self.colors
        screen_w, screen_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        width, height = min(1080, screen_w - 40), min(780, screen_h - 90)
        self.root.geometry(f"{width}x{height}+{(screen_w - width) // 2}+{max((screen_h - height) // 3, 0)}")
        self.root.minsize(min(880, width), min(660, height))

        sidebar = tk.Frame(self.root, bg=c['sidebar'], width=200)
        sidebar.pack(side='left', fill='y')
        sidebar.pack_propagate(False)
        self.build_brand(sidebar)

        self.content = tk.Frame(self.root, bg=c['bg'])
        self.content.pack(side='left', fill='both', expand=True)

        self.nav_items = {}
        self.pages = {}
        self.active_page = None

        self.courier_orders = []
        self.courier_4x4_var = tk.BooleanVar(value=False)

        self.add_nav_page(sidebar, 'labels', 'Shiprocket Labels', self.setup_label_ui)
        self.add_nav_page(sidebar, 'courier', 'Courier Labels', self.setup_courier_ui)
        self.add_nav_page(sidebar, 'st', 'ST Courier', self.setup_st_courier_ui)
        self.add_nav_page(sidebar, 'delhivery', 'Delhivery Direct', self.setup_delhivery_ui)
        self.show_page('labels')

        for number, name in enumerate(self.pages, 1):
            self.root.bind(f'<Control-Key-{number}>', lambda _e, n=name: self.show_page(n))
        self.root.bind('<Control-o>', lambda _e: self.run_page_shortcut('browse_input'))
        self.root.bind('<Control-Return>', lambda _e: self.run_page_shortcut('process_button'))
        self.root.bind('<Control-p>', lambda _e: self.run_page_shortcut('print_button'))

    def build_brand(self, sidebar):
        c = self.colors
        brand = tk.Frame(sidebar, bg=c['surface'])
        brand.pack(fill='x')
        try:
            logo = fitz.Pixmap(self.resource_path("Logo.png"))
            logo = fitz.Pixmap(logo, 96, round(96 * logo.height / logo.width))
            self.logo_image = tk.PhotoImage(data=logo.tobytes("png"))
            tk.Label(brand, image=self.logo_image, bg=c['surface']).pack(pady=(12, 4))
        except (tk.TclError, RuntimeError):
            self.make_label(brand, "Tulir Naturals", font='heading', fg='accent').pack(pady=(16, 2))
        self.make_label(brand, "Label Processor", font='small', fg='muted').pack(pady=(0, 10))
        tk.Frame(sidebar, bg=c['sidebar'], height=12).pack(fill='x')

    def add_nav_page(self, sidebar, name, title, build_page):
        c = self.colors
        page_frame = tk.Frame(self.content, bg=c['bg'])
        build_page(page_frame)
        self.pages[name] = page_frame

        item = tk.Label(sidebar, text=title, anchor='w', padx=18, pady=11, cursor='hand2',
                        font=self.fonts['body'], bg=c['sidebar'], fg=c['sidebar_text'])
        item.pack(fill='x')
        item.bind('<Button-1>', lambda _e: self.show_page(name))
        item.bind('<Enter>', lambda _e: name != self.active_page and item.config(bg=c['sidebar_hover']))
        item.bind('<Leave>', lambda _e: name != self.active_page and item.config(bg=c['sidebar']))
        self.nav_items[name] = item

    def show_page(self, name):
        c = self.colors
        for page_name, page_frame in self.pages.items():
            if page_name == name:
                page_frame.pack(fill='both', expand=True, padx=22, pady=18)
            else:
                page_frame.pack_forget()
            self.nav_items[page_name].config(
                bg=c['sidebar_active'] if page_name == name else c['sidebar'],
                fg='#FFFFFF' if page_name == name else c['sidebar_text'],
                font=self.fonts['strong'] if page_name == name else self.fonts['body'])
        self.active_page = name

    def run_page_shortcut(self, action):
        page = self.processor_pages.get(self.active_page)
        if not page:
            return
        if action == 'browse_input':
            if not page.busy:
                self.browse_input(page)
        else:
            getattr(page, action).invoke()

    def build_processor_page(self, parent, key, title, subtitle, fallback_dir, suffix, folder_var, process, add_options=None):
        """Build the shared choose-file, process, review layout used by the PDF tabs."""
        page = SimpleNamespace(key=key, title=title, fallback_dir=fallback_dir, suffix=suffix,
                               input_var=tk.StringVar(), output_var=tk.StringVar(), folder_var=folder_var,
                               busy=False, started=0.0, log_visible=False)
        self.processor_pages[key] = page

        self.make_page_header(parent, title, subtitle)

        files = self.make_card(parent)
        files.outer.pack(fill='x', pady=(0, 12))
        files.columnconfigure(1, weight=1)
        rows = [
            ("Labels PDF", page.input_var, "Choose PDF…", lambda: self.browse_input(page)),
            ("Save as", page.output_var, "Change…", lambda: self.browse_output(page)),
            ("Default folder", page.folder_var, "Change…", lambda: self.browse_default_output_folder(page.folder_var)),
        ]
        for row, (label, variable, button_text, command) in enumerate(rows):
            self.make_label(files, label, font='strong').grid(row=row, column=0, sticky='w', padx=(0, 14), pady=4)
            ttk.Entry(files, textvariable=variable, state='readonly').grid(row=row, column=1, sticky='we', pady=4)
            ttk.Button(files, text=button_text, command=command, width=12).grid(row=row, column=2, padx=(10, 0), pady=4)

        actions = tk.Frame(parent, bg=self.colors['bg'])
        actions.pack(fill='x', pady=(0, 12))
        page.process_button = ttk.Button(actions, text="Process PDF", style='Accent.TButton',
                                         command=process, state='disabled')
        page.process_button.pack(side='left')
        page.print_button = ttk.Button(actions, text="Open to Print", state='disabled',
                                       command=lambda: self.open_output(page))
        page.print_button.pack(side='left', padx=(10, 0))
        page.clear_button = ttk.Button(actions, text="Clear", command=lambda: self.clear_page(page))
        page.clear_button.pack(side='left', padx=(10, 0))
        if add_options:
            add_options(actions)

        status = self.make_card(parent)
        status.outer.pack(fill='x', pady=(0, 12))
        page.status_box = tk.Frame(status)
        page.status_box.pack(fill='x')
        page.status_title = tk.Label(page.status_box, font=self.fonts['strong'], anchor='w', justify='left')
        page.status_title.pack(fill='x', padx=12, pady=(9, 0))
        page.status_detail = tk.Label(page.status_box, font=self.fonts['small'], anchor='w', justify='left')
        page.status_detail.pack(fill='x', padx=12, pady=(1, 9))
        page.status_box.bind('<Configure>', lambda e: page.status_detail.config(wraplength=max(e.width - 30, 100)))
        page.progress = ttk.Progressbar(status, mode='determinate')

        page.stats_frame = tk.Frame(parent, bg=self.colors['bg'])
        page.stats_frame.pack(fill='x')

        log_bar = tk.Frame(parent, bg=self.colors['bg'])
        log_bar.pack(fill='x')
        page.log_toggle = ttk.Button(log_bar, text="Show processing log ▸", style='Link.TButton',
                                     command=lambda: self.toggle_log(page))
        page.log_toggle.pack(side='left')
        self.make_label(log_bar, "Ctrl+O choose   ·   Ctrl+Enter process", font='small', fg='muted',
                        bg='bg').pack(side='right')
        page.log_controls = tk.Frame(log_bar, bg=self.colors['bg'])
        ttk.Button(page.log_controls, text="Save log", style='Link.TButton',
                   command=lambda: self.save_log(page)).pack(side='left', padx=(0, 14))
        ttk.Button(page.log_controls, text="Clear log", style='Link.TButton',
                   command=lambda: self.clear_log(page)).pack(side='left')

        page.log_frame = tk.Frame(parent, bg=self.colors['bg'])
        page.log_text = self.make_text_area(page.log_frame, height=6, wrap=tk.WORD,
                                            font=self.fonts['mono'], state='disabled')
        scrollbar = ttk.Scrollbar(page.log_frame, orient=tk.VERTICAL, command=page.log_text.yview)
        page.log_text.configure(yscrollcommand=scrollbar.set)
        page.log_text.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        page.input_var.trace_add('write', lambda *_: self.refresh_page_state(page))
        page.output_var.trace_add('write', lambda *_: self.refresh_page_state(page))
        self.refresh_page_state(page)
        return page

    def setup_label_ui(self, parent):
        self.labels_page = self.build_processor_page(
            parent, 'labels', "Shiprocket Labels", "Sort a bulk Shiprocket PDF by product and mark each label.",
            "label_processor", "_processed", self.default_output_dir, self.process_pdf,
            add_options=lambda frame: ttk.Checkbutton(frame, text="4x4 labels",
                                                      variable=self.is_4x4_var).pack(side='left', padx=(16, 0)))

    def setup_st_courier_ui(self, parent):
        self.st_page = self.build_processor_page(
            parent, 'st', "ST Courier", "Sort ST Courier labels by product and highlight the phone number.",
            "st_courier", "_ST_processed", self.st_default_output_dir, self.process_st_pdf)

    def setup_delhivery_ui(self, parent):
        self.delhivery_page = self.build_processor_page(
            parent, 'delhivery', "Delhivery Direct", "Sort Delhivery Direct labels, mark products and highlight the phone number.",
            "delhivery_direct", "_processed", self.delhivery_default_output_dir, self.process_delhivery_pdf)

    def refresh_page_state(self, page):
        """Keep the buttons and the idle prompt in step with the chosen files."""
        if page.busy:
            return
        ready = bool(page.input_var.get() and page.output_var.get())
        page.process_button.config(state='normal' if ready else 'disabled')
        if str(page.print_button.cget('state')) != 'normal':
            if ready:
                self.set_status(page, 'idle', "Ready to process", os.path.basename(page.input_var.get()))
            else:
                self.set_status(page, 'idle', "Choose a labels PDF to get started")

    def set_status(self, page, kind, title, detail=""):
        background, foreground = self.status_colors[kind]
        page.status_box.config(bg=background)
        page.status_title.config(text=title, bg=background, fg=foreground)
        page.status_detail.config(text=detail, bg=background, fg=foreground)
        if kind == 'working':
            page.progress.pack(fill='x', pady=(10, 0))
        else:
            page.progress.pack_forget()

    def report_progress(self, page, step, steps, message):
        """Update the progress display from a worker thread, at most every few pages."""
        if step % PROGRESS_EVERY_STEPS and step != steps:
            return
        self.root.after(0, self._apply_progress, page, step, steps, message)

    def _apply_progress(self, page, step, steps, message):
        if page.busy:
            page.progress.config(maximum=steps, value=step)
            self.set_status(page, 'working', "Processing…", message)

    def show_tiles(self, page, tiles):
        """Show a result summary as tiles of (title, value, detail, kind)."""
        self.clear_tiles(page)
        row = tk.Frame(page.stats_frame, bg=self.colors['bg'])
        row.pack(fill='x', pady=(0, 10))
        for title, value, detail, kind in tiles:
            tile = self.make_card(row)
            tile.outer.pack(side='left', fill='both', expand=True, padx=(0, 8))
            self.make_label(tile, title, font='small', fg='muted').pack(anchor='w')
            color = self.status_colors['warning'][1] if kind == 'warning' else self.colors['text']
            value_label = self.make_label(tile, str(value), font='number')
            value_label.config(fg=color)
            value_label.pack(anchor='w')
            if detail:
                self.make_label(tile, detail, font='small', fg='muted', justify='left').pack(anchor='w')

    def clear_tiles(self, page):
        for widget in page.stats_frame.winfo_children():
            widget.destroy()
        # An empty frame keeps its last height unless it is told to shrink.
        page.stats_frame.config(height=1)

    def toggle_log(self, page):
        page.log_visible = not page.log_visible
        if page.log_visible:
            page.log_frame.pack(fill='both', expand=True, pady=(4, 0))
            page.log_controls.pack(side='right', padx=(0, 24))
            page.log_toggle.config(text="Hide processing log ▾")
        else:
            page.log_frame.pack_forget()
            page.log_controls.pack_forget()
            page.log_toggle.config(text="Show processing log ▸")

    def setup_courier_ui(self, parent):
        """Create UI for Courier PDF Generator"""
        header = self.make_page_header(parent, "Courier Labels", "Build a queue of orders and generate courier labels.")
        ttk.Button(header, text="Settings", command=self.open_settings).place(relx=1.0, rely=0.0, anchor='ne')

        form = self.make_card(parent, "Add order")
        form.outer.pack(fill='x', pady=(0, 12))
        grid = tk.Frame(form, bg=self.colors['surface'])
        grid.pack(fill='x')
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(4, weight=1)

        self.make_label(grid, "Order ID", font='strong').grid(row=0, column=0, sticky='w', padx=(0, 12), pady=4)
        self.c_order_id = ttk.Entry(grid)
        self.c_order_id.grid(row=0, column=1, sticky='we', pady=4)
        ttk.Button(grid, text="Fetch Info", command=self.fetch_shiprocket_details).grid(row=0, column=2, padx=(8, 18), pady=4)

        self.make_label(grid, "Phone", font='strong').grid(row=0, column=3, sticky='w', padx=(0, 12), pady=4)
        self.c_phone = ttk.Entry(grid)
        self.c_phone.grid(row=0, column=4, sticky='we', pady=4)

        self.make_label(grid, "Items & Qty", font='strong').grid(row=1, column=0, sticky='w', padx=(0, 12), pady=4)
        self.c_items = ttk.Entry(grid)
        self.c_items.grid(row=1, column=1, columnspan=4, sticky='we', pady=4)

        self.make_label(grid, "Address", font='strong').grid(row=2, column=0, sticky='nw', padx=(0, 12), pady=4)
        self.c_address = self.make_text_area(grid, height=3, font=self.fonts['body'])
        self.c_address.grid(row=2, column=1, columnspan=4, sticky='we', pady=4)

        form_actions = tk.Frame(form, bg=self.colors['surface'])
        form_actions.pack(fill='x', pady=(8, 0))
        ttk.Button(form_actions, text="Add to Queue", command=self.add_courier_order).pack(side='right')

        queue = self.make_card(parent, "Order queue")
        queue.outer.pack(fill='both', expand=True, pady=(0, 12))
        table = tk.Frame(queue, bg=self.colors['surface'])
        table.pack(fill='both', expand=True)

        self.tree = ttk.Treeview(table, columns=('order_id', 'phone', 'items', 'address'), show='headings', height=5)
        for column, heading, width in (('order_id', 'Order ID', 100), ('phone', 'Phone', 110),
                                       ('items', 'Items', 200), ('address', 'Address', 300)):
            self.tree.heading(column, text=heading, anchor='w')
            self.tree.column(column, width=width, anchor='w')

        scrollbar = ttk.Scrollbar(table, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        actions = tk.Frame(parent, bg=self.colors['bg'])
        actions.pack(fill='x')
        ttk.Button(actions, text="Remove Selected", command=self.delete_courier_order).pack(side='left')
        ttk.Button(actions, text="Update Shopify", command=self.update_shopify_comments).pack(side='left', padx=(10, 0))
        ttk.Button(actions, text="Generate Labels PDF", style='Accent.TButton',
                   command=self.generate_courier_labels).pack(side='right')
        ttk.Checkbutton(actions, text="4x4 labels", variable=self.courier_4x4_var).pack(side='right', padx=(0, 14))

    def update_shopify_comments(self):
        url = self.shiprocket_config.get("shopify_url")
        token = self.shiprocket_config.get("shopify_token")
        
        if not url or not token:
            messagebox.showerror("Configuration Error", "Please configure Shopify Store URL and Access Token in Settings.")
            self.open_settings()
            return
            
        if not self.courier_orders:
            messagebox.showinfo("Empty Queue", "No orders to update.")
            return

        # Ensure URL is formatted correctly (https://shop.myshopify.com)
        if not url.startswith("http"):
            url = f"https://{url}"
        
        # Remove trailing slash
        url = url.rstrip("/")

        success_count = 0
        fail_count = 0
        
        # Run in thread to prevent freezing
        threading.Thread(target=self._process_shopify_updates, args=(url, token)).start()

    def open_pdf_in_memory(self, input_path):
        """Open a PDF from bytes so the output may overwrite the input file."""
        with open(input_path, 'rb') as f:
            return fitz.open(stream=f.read(), filetype="pdf")

    def reorder_pages(self, doc, page_order):
        """Reorder pages in place and limit each page to the resources it draws.

        Shiprocket bulk PDFs share one Resources dict listing every page's form
        across all pages. Copying pages with insert_pdf duplicates that whole
        list per page, so output size and memory grow with pages squared.
        """
        doc.select(page_order)

        shared_xobjects = {}
        for page in doc:
            kind, value = doc.xref_get_key(page.xref, "Resources")
            if kind != "xref":
                continue
            res_xref = int(value.split()[0])

            if res_xref not in shared_xobjects:
                kind, value = doc.xref_get_key(res_xref, "XObject")
                shared_xobjects[res_xref] = (
                    dict(XOBJECT_ENTRY_PATTERN.findall(value)) if kind == "dict" else {}
                )
            xobjects = shared_xobjects[res_xref]
            if not xobjects:
                continue

            used = {}
            for name in XOBJECT_DO_PATTERN.findall(page.read_contents().decode('latin-1')):
                if name in xobjects:
                    used[name] = xobjects[name]

            # A form without its own Resources draws from the page's, so it
            # may need entries the page content does not name directly.
            if any(
                doc.xref_get_key(int(xref), "Subtype")[1] == "/Form"
                and doc.xref_get_key(int(xref), "Resources")[0] == "null"
                for xref in used.values()
            ):
                continue

            entries = []
            for key in doc.xref_get_keys(res_xref):
                if key != "XObject":
                    entries.append(f"/{key} {doc.xref_get_key(res_xref, key)[1]}")
            entries.append("/XObject<<" + "".join(f"/{n} {x} 0 R" for n, x in used.items()) + ">>")
            doc.xref_set_key(page.xref, "Resources", "<<" + "".join(entries) + ">>")

    def describe_unrecognized_pages(self, unrecognized_pages):
        page_numbers = ", ".join(str(i + 1) for i in unrecognized_pages[:MAX_LISTED_PAGES])
        if len(unrecognized_pages) > MAX_LISTED_PAGES:
            page_numbers += f" and {len(unrecognized_pages) - MAX_LISTED_PAGES} more"
        return (f"{len(unrecognized_pages)} page(s) had no recognized product and were "
                f"placed unsorted at the end of the PDF. Input page(s): {page_numbers}")

    def browse_input(self, page):
        file_path = filedialog.askopenfilename(
            title=f"Select {page.title} PDF",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        if file_path:
            page.print_button.config(state='disabled')
            self.clear_tiles(page)
            self.set_default_output_path(file_path, page.output_var, page.folder_var,
                                         page.fallback_dir, page.suffix)
            page.input_var.set(file_path)
            self.append_log(page, f"Input file selected: {os.path.basename(file_path)}")

    def browse_output(self, page):
        file_path = filedialog.asksaveasfilename(
            title=f"Save Processed {page.title} PDF",
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        if file_path:
            page.output_var.set(file_path)
            folder_path = os.path.dirname(file_path)
            if folder_path:
                page.folder_var.set(folder_path)
            self.append_log(page, f"Output location set: {os.path.basename(file_path)}")

    def clear_page(self, page):
        if page.busy:
            return
        page.print_button.config(state='disabled')
        page.input_var.set("")
        page.output_var.set("")
        self.clear_log(page)
        self.clear_tiles(page)

    def start_processing(self, page, worker, *extra_args):
        if page.busy:
            return

        input_path = page.input_var.get()
        output_path = page.output_var.get()

        if not input_path:
            messagebox.showerror("Error", "Please select an input PDF file.")
            return

        if not output_path:
            messagebox.showerror("Error", "Please select an output PDF file.")
            return

        if not os.path.exists(input_path):
            messagebox.showerror("Error", "Input file does not exist.")
            return

        page.busy = True
        page.started = time.perf_counter()
        page.process_button.config(state='disabled', text="Processing…")
        page.print_button.config(state='disabled')
        page.clear_button.config(state='disabled')
        page.progress.config(value=0, maximum=1)
        self.set_status(page, 'working', "Processing…", "Opening PDF")
        self.clear_log(page)
        self.clear_tiles(page)

        thread = threading.Thread(target=worker, args=(input_path, output_path, *extra_args))
        thread.daemon = True
        thread.start()

    def finish_processing(self, page, output_path, page_count, unrecognized_pages=()):
        elapsed = time.perf_counter() - page.started
        self.reset_page_controls(page)
        if not os.path.exists(output_path):
            self.set_status(page, 'error', "No output file was created", output_path)
            return

        page.print_button.config(state='normal')
        if unrecognized_pages:
            self.set_status(page, 'warning', f"Done, but {len(unrecognized_pages)} page(s) need checking",
                            self.describe_unrecognized_pages(unrecognized_pages))
            messagebox.showwarning(
                "Check Unrecognized Pages",
                f"PDF processed, but please check these labels.\n\n"
                f"{self.describe_unrecognized_pages(unrecognized_pages)}\n\n"
                f"Output saved to:\n{output_path}"
            )
        else:
            self.set_status(page, 'success', f"Done: {page_count} pages in {elapsed:.1f}s. Ready to print.", output_path)

    def fail_processing(self, page, error):
        self.reset_page_controls(page)
        self.set_status(page, 'error', "Processing failed", str(error))
        messagebox.showerror("Error", f"Failed to process PDF: {error}")

    def reset_page_controls(self, page):
        page.busy = False
        page.process_button.config(state='normal', text="Process PDF")
        page.clear_button.config(state='normal')

    def open_output(self, page):
        output_path = page.output_var.get()
        if output_path and os.path.exists(output_path):
            try:
                self.append_log(page, "Opening converted PDF...")
                if sys.platform == 'win32':
                    os.startfile(output_path)
                else:
                    subprocess.run(['open' if sys.platform == 'darwin' else 'xdg-open', output_path], check=True)
            except Exception as e:
                error_msg = f"Could not open PDF: {e}"
                self.append_log(page, error_msg)
                messagebox.showerror("Error", error_msg)
        else:
            messagebox.showerror("Error", "Converted PDF not found.")

    def append_log(self, page, message):
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        page.log_text.config(state='normal')
        page.log_text.insert('end', f"[{timestamp}] {message}\n")
        page.log_text.see('end')
        page.log_text.config(state='disabled')

    def clear_log(self, page):
        page.log_text.config(state='normal')
        page.log_text.delete('1.0', 'end')
        page.log_text.config(state='disabled')

    def save_log(self, page):
        filename = filedialog.asksaveasfilename(
            title="Save Log File",
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(page.log_text.get('1.0', 'end'))
                self.append_log(page, f"Log saved to {os.path.basename(filename)}")
            except Exception as e:
                messagebox.showerror("Error", f"Could not save log: {e}")

    def process_st_pdf(self):
        self.start_processing(self.st_page, self._process_st_pdf_thread)

    def process_delhivery_pdf(self):
        self.start_processing(self.delhivery_page, self._process_delhivery_pdf_thread)

    def _process_delhivery_pdf_thread(self, input_path, output_path):
        try:
            self.delhivery_log_message("Starting Delhivery Direct PDF processing...")

            doc = self.open_pdf_in_memory(input_path)
            total_pages = len(doc)
            self.delhivery_log_message(f"Opened PDF with {total_pages} pages")

            marked_pages = []
            unrecognized_pages = []
            self.delhivery_log_message("Processing pages...")

            for i, page in enumerate(doc):
                self.report_progress(self.delhivery_page, i + 1, total_pages * 2, f"Reading page {i + 1} of {total_pages}")
                if i % 25 == 0 or i == total_pages - 1:
                    self.delhivery_log_message(f"Processing page {i+1}/{total_pages}")

                text = page.get_text()
                products = self.extract_delhivery_products(text)
                if products:
                    marked_pages.append((i, products))
                else:
                    unrecognized_pages.append(i)

            self.delhivery_log_message(f"Found {len(marked_pages)} pages with recognized products")
            if unrecognized_pages:
                self.delhivery_log_message(f"WARNING: {self.describe_unrecognized_pages(unrecognized_pages)}")
            self.delhivery_log_message("Sorting pages by product and quantity...")

            final_page_order = self.sort_delhivery_marked_pages(marked_pages)
            final_page_order += [(i, []) for i in unrecognized_pages]
            self.delhivery_log_message("Creating new PDF with reordered pages...")

            self.reorder_pages(doc, [page_num for page_num, _ in final_page_order])
            self.root.after(0, self.show_product_summary, self.delhivery_page, marked_pages, unrecognized_pages)
            for step, (new_page, (_, products)) in enumerate(zip(doc, final_page_order), 1):
                self.report_progress(self.delhivery_page, total_pages + step, total_pages * 2, f"Marking label {step} of {total_pages}")
                if products:
                    label_parts = []
                    for family_code, qty, _ in products:
                        family_name = {0: 'OIL', 1: 'POTLI', 2: 'VARICO'}.get(family_code, 'OTHER')
                        label_parts.append(self.format_product_label(family_name, qty))
                    label_text = ' | '.join(label_parts)
                    marker_x = 20
                    marker_y = new_page.rect.y1 - 72
                    new_page.insert_text(
                        fitz.Point(marker_x, marker_y),
                        label_text,
                        fontname="Courier-Bold",
                        fontsize=12,
                        color=(1, 0, 0)
                    )

                text = new_page.get_text()
                for line in text.splitlines():
                    line_str = line.strip()
                    line_upper = line_str.upper()
                    if re.match(r'^(PH|PHONE|MOBILE)\s*[:\-]?\s*\+?\d', line_upper):
                        rects = new_page.search_for(line_str)
                        for rect in rects:
                            p1 = fitz.Point(rect.x0, rect.y1 + 1)
                            p2 = fitz.Point(rect.x1, rect.y1 + 1)
                            new_page.draw_line(p1, p2, color=(0, 0, 0), width=2)
                            p3 = fitz.Point(rect.x0, rect.y0 - 1)
                            p4 = fitz.Point(rect.x1, rect.y0 - 1)
                            new_page.draw_line(p3, p4, color=(0, 0, 0), width=2)
                            new_page.insert_text(
                                (rect.x1 + 10, rect.y1 - 2),
                                "<-- CALL THIS NUMBER",
                                fontname="hebo",
                                fontsize=12,
                                color=(0, 0, 0)
                            )

            doc.save(output_path, garbage=4, deflate=True)
            doc.close()

            self.delhivery_log_message("PDF processing completed successfully!")
            self.root.after(0, self.finish_processing, self.delhivery_page, output_path, total_pages, unrecognized_pages)

        except Exception as e:
            self.delhivery_log_message(f"ERROR: {e}")
            self.root.after(0, self.fail_processing, self.delhivery_page, e)

    def delhivery_log_message(self, message):
        self.root.after(0, self.append_log, self.delhivery_page, message)

    def extract_delhivery_products(self, text):
        """Extract product families and quantities from Delhivery Direct label text."""
        seen = set()
        products = []
        lines = text.splitlines()

        # Newer Delhivery labels combine several line items into one Product Name
        # cell, for example:
        # Tulir Naturals - Massager Potli (2), Tulir Naturals - Varico Oil (1),
        # Tulir Naturals Oil 100ml (1)
        compact_patterns = (
            (0, 'Tulir Naturals Oil 100ml',
             re.compile(r'(?i)tulir\s+naturals(?:\s*(?:-|:)\s*)?(?:oil)?\s*100\s*ml|oil\s*100\s*ml')),
            (1, 'Tulir Naturals - Massager Potli',
             re.compile(r'(?i)tulir\s+naturals(?:\s*(?:-|:)\s*)?(?:massager\s*)?potli|(?:massager\s*)?potli')),
            (2, 'Tulir Naturals - Varico Oil',
             re.compile(r'(?i)tulir\s+naturals(?:\s*(?:-|:)\s*)?varico(?:\s+oil)?|varico(?:\s+oil)?')),
        )

        compact_matches = []
        for family_code, product_name, pattern in compact_patterns:
            matches = list(pattern.finditer(text))
            if not matches:
                continue

            family_qty = 0
            for match in matches:
                quantity = 1
                following = text[match.end():match.end() + 45]

                explicit_quantity = re.search(
                    r'(?i)^\s*\(\s*(\d+)\s*\)|'
                    r'^\s*(?:-|:|\u2013|\u2014)\s*(\d+)\b|'
                    r'^\s*(?:x|qty|quantity)\s*[:\-]?\s*(\d+)\b',
                    following
                )
                if explicit_quantity:
                    quantity = int(next(group for group in explicit_quantity.groups() if group is not None))
                else:
                    # Repeated product names represent an explicit quantity in
                    # labels that do not include a separate quantity suffix.
                    quantity = len(matches)

                family_qty = max(family_qty, quantity)

            compact_matches.append((family_code, family_qty, product_name))

        # Only use the compact parser when it finds multiple families. This
        # avoids overriding the established single-item/SKU extraction.
        if len(compact_matches) > 1:
            for family_code, qty, product_name in compact_matches:
                product_key = (family_code, qty, product_name)
                if product_key not in seen:
                    seen.add(product_key)
                    products.append(product_key)
            return products

        def assign_family(product_label):
            normalized = product_label.lower()
            if 'potli' in normalized:
                return 'Potli', 'Tulir Naturals - Massager Potli'
            if 'varico' in normalized:
                return 'Varico', 'Tulir Naturals - Varico Oil'
            if 'oil' in normalized or '100ml' in normalized:
                return 'Oil', 'Tulir Naturals Oil 100ml'
            return 'Unknown', product_label.strip()

        def extract_qty(index):
            qty = 1
            qty_patterns = [
                r'qty\s*[:\-]?\s*(\d+)',
                r'x\s*(\d+)',
                r'(\d+)\s*pcs?',
                r'^(\d+)$'
            ]

            for offset in range(0, 5):
                scan_index = index + offset
                if scan_index >= len(lines):
                    break
                candidate = lines[scan_index].strip()
                if not candidate:
                    continue
                for pattern in qty_patterns:
                    match = re.search(pattern, candidate, re.IGNORECASE)
                    if match:
                        return int(match.group(1))
            return qty

        for i, line in enumerate(lines):
            line_stripped = line.strip()
            if not line_stripped:
                continue

            normalized_line = re.sub(r'\s+', ' ', line_stripped).lower()
            if 'product name' in normalized_line or 'qty' in normalized_line:
                continue
            if normalized_line.startswith('seller:'):
                continue
            if not normalized_line.startswith('tulir naturals'):
                continue

            family, product_name = assign_family(line_stripped)
            qty = extract_qty(i)
            family_code = 0 if family == 'Oil' else 1 if family == 'Potli' else 2 if family == 'Varico' else 3
            product_key = (family_code, qty, product_name)
            if product_key not in seen:
                seen.add(product_key)
                products.append(product_key)

        if not products:
            sku_labels = self.extract_skus_from_page(lines)
            for sku, label_text in sku_labels:
                qty = 1
                if 'x' in label_text:
                    try:
                        qty = int(label_text.split('x')[1])
                    except Exception:
                        qty = 1

                product_name = label_text.replace('→', '').strip()
                family, product_name = assign_family(product_name)
                family_code = 0 if family == 'Oil' else 1 if family == 'Potli' else 2 if family == 'Varico' else 3
                product_key = (family_code, qty, product_name)
                if product_key not in seen:
                    seen.add(product_key)
                    products.append(product_key)

        return products

    def sort_delhivery_marked_pages(self, marked_pages):
        """Sort Delhivery pages by product family and quantity, grouping identical product+qty together."""
        def get_sort_key(products_list):
            if not products_list:
                return (2, tuple(), "")

            is_multi = 1 if len(products_list) > 1 else 0
            sorted_products = sorted(products_list, key=lambda x: (x[0], x[1]))
            product_qty_pairs = tuple((p[0], p[1]) for p in sorted_products)
            primary_name = sorted_products[0][2] if sorted_products else ""
            return (is_multi, product_qty_pairs, primary_name)

        sorted_pages = sorted(marked_pages, key=lambda x: get_sort_key(x[1]))

        self.delhivery_log_message(f"\nSorted order for {len(sorted_pages)} pages:")
        for idx, (page_num, products) in enumerate(sorted_pages, 1):
            product_details = []
            for p in products:
                family_name = {0: 'Oil', 1: 'Potli', 2: 'Varico'}.get(p[0], 'Other')
                product_details.append(f"{family_name} qty {p[1]}")
            details_str = ' | '.join(product_details)
            self.delhivery_log_message(f"  {idx}. Page {page_num + 1}: {details_str}")

        return sorted_pages

    def _process_st_pdf_thread(self, input_path, output_path):
        try:
            self.st_log_message("Starting ST PDF processing...")
            
            doc = self.open_pdf_in_memory(input_path)
            total_pages = len(doc)
            self.st_log_message(f"Opened PDF with {total_pages} pages")
            
            marked_pages = []
            unrecognized_pages = []

            self.st_log_message("Processing pages...")
            
            for i, page in enumerate(doc):
                self.report_progress(self.st_page, i + 1, total_pages * 2, f"Reading page {i + 1} of {total_pages}")
                if i % 25 == 0 or i == total_pages - 1:
                    self.st_log_message(f"Processing page {i+1}/{total_pages}")
                
                text = page.get_text()
                
                # Extract products from this page using ST product names
                products = self.extract_st_products(text)
                
                if products:
                    marked_pages.append((i, products))
                else:
                    unrecognized_pages.append(i)

            self.st_log_message(f"Found {len(marked_pages)} pages with products")
            if unrecognized_pages:
                self.st_log_message(f"WARNING: {self.describe_unrecognized_pages(unrecognized_pages)}")

            self.st_log_message("Sorting pages by product and quantity...")
            final_page_order = self.sort_st_marked_pages(marked_pages)
            final_page_order += [(i, []) for i in unrecognized_pages]

            self.st_log_message("Creating new PDF with reordered pages...")
            self.reorder_pages(doc, [i for i, _ in final_page_order])

            self.root.after(0, self.show_product_summary, self.st_page, marked_pages, unrecognized_pages)
            for step, new_page in enumerate(doc, 1):
                self.report_progress(self.st_page, total_pages + step, total_pages * 2, f"Marking label {step} of {total_pages}")
                # Highlight the Deliver To phone number to ensure couriers use it
                text = new_page.get_text()
                for line in text.splitlines():
                    line_str = line.strip()
                    line_upper = line_str.upper()
                    if re.match(r'^PH(?:ONE)?\s*:\s*\+?\d', line_upper):
                        rects = new_page.search_for(line_str)
                        for rect in rects:
                            # Instead of a border or box, let's draw an underline, 
                            # an overline, and increase visibility by stamping a 
                            # prominent "CALL THIS -->" text right next to it.
                            
                            # Thicker underline
                            p1 = fitz.Point(rect.x0, rect.y1 + 1)
                            p2 = fitz.Point(rect.x1, rect.y1 + 1)
                            new_page.draw_line(p1, p2, color=(0, 0, 0), width=2)
                            
                            # Thicker overline
                            p3 = fitz.Point(rect.x0, rect.y0 - 1)
                            p4 = fitz.Point(rect.x1, rect.y0 - 1)
                            new_page.draw_line(p3, p4, color=(0, 0, 0), width=2)
                            
                            # Add a guiding pointer text to the right 
                            # Adjust X coordinate depending on page width, 
                            # but usually ST labels have some whitespace right of the phone
                            new_page.insert_text(
                                (rect.x1 + 10, rect.y1 - 2),
                                "<-- CALL THIS NUMBER",
                                fontname="hebo",
                                fontsize=12,
                                color=(0, 0, 0)
                            )
            
            doc.save(output_path, garbage=4, deflate=True)
            doc.close()

            self.st_log_message("PDF processing completed successfully!")
            self.root.after(0, self.finish_processing, self.st_page, output_path, total_pages, unrecognized_pages)
        
        except Exception as e:
            self.st_log_message(f"ERROR: {e}")
            self.root.after(0, self.fail_processing, self.st_page, e)
    
    def st_log_message(self, message):
        """Append message to ST log"""
        self.root.after(0, self.append_log, self.st_page, message)
    
    def extract_st_products(self, text):
        """
        Extract unique product names and quantities from ST label text in table format.
        Looks for "Product Name" and "Qty" columns in the table.
        Returns: list of (product_family, qty, product_name) tuples, deduplicated
        """
        seen = set()
        products = []
        
        # Define ST product patterns - these are the actual product names
        st_products = {
            r'(?i)tulir\s+naturals\s+oil\s+100ml': ('Oil', 'Tulir Naturals Oil 100ml'),
            r'(?i)tulir\s+naturals\s*-?\s*massager\s+potli': ('Potli', 'Tulir Naturals - Massager Potli'),
            r'(?i)tulir\s+naturals\s*-?\s*varico\s+oil': ('Varico', 'Tulir Naturals - Varico Oil'),
        }
        
        lines = text.splitlines()
        
        # Find lines with product names
        for i, line in enumerate(lines):
            line_stripped = line.strip()
            
            if not line_stripped:
                continue
            
            # Check each product pattern
            for pattern, (family, product_name) in st_products.items():
                if re.search(pattern, line):
                    qty = 1
                    
                    # Strategy 1: Look for pipe-separated value (table format with |)
                    if '|' in line:
                        parts = line.split('|')
                        if len(parts) >= 2:
                            qty_part = parts[-1].strip()
                            qty_match = re.search(r'(\d+)', qty_part)
                            if qty_match:
                                qty = int(qty_match.group(1))
                    
                    # Strategy 2: Look for quantity on next line (below product name in table)
                    elif i + 1 < len(lines):
                        next_line = lines[i + 1].strip()
                        qty_match = re.search(r'^\d+$', next_line)  # Just a number
                        if qty_match:
                            qty = int(next_line)
                    
                    # Strategy 3: Look for digit at end of current line
                    if qty == 1:
                        qty_match = re.search(r'(\d+)\s*$', line)
                        if qty_match:
                            qty_str = qty_match.group(1)
                            # Make sure it's not part of the product name (like "100ml")
                            if qty_str not in line_stripped.split()[-1] or '100' not in line_stripped:
                                qty = int(qty_str)
                    
                    # Family mapping
                    if family == 'Oil':
                        family_code = 0
                    elif family == 'Potli':
                        family_code = 1
                    elif family == 'Varico':
                        family_code = 2
                    else:
                        family_code = 3
                    
                    # Deduplicate
                    product_key = (family_code, qty, product_name)
                    if product_key not in seen:
                        seen.add(product_key)
                        products.append(product_key)
                    
                    break
        
        return products
    
    def sort_st_marked_pages(self, marked_pages):
        """
        Sort pages by product family and quantity, grouping identical product+qty together.
        Format: (page_index, [(family_code, qty, product_name), ...])
        Returns: list of (page_index, products) sorted correctly
        """
        def get_sort_key(products_list):
            """
            Create sort key that groups pages by product+quantity combination.
            Sorting priority:
            1. Single product pages before multi-product pages
            2. For each product in order: (family, qty)
            3. Product name as final tiebreaker
            """
            if not products_list:
                return (2, tuple(), "")
            
            # Check if single or multi product
            is_multi = 1 if len(products_list) > 1 else 0
            
            # Sort products within page by family, then quantity
            sorted_products = sorted(products_list, key=lambda x: (x[0], x[1]))
            
            # Create a tuple of (family, qty) pairs for each product - this is the main grouping key
            product_qty_pairs = tuple((p[0], p[1]) for p in sorted_products)
            
            # Get primary product name for tiebreaker
            primary_name = sorted_products[0][2] if sorted_products else ""
            
            return (is_multi, product_qty_pairs, primary_name)
        
        # Sort all pages
        sorted_pages = sorted(marked_pages, key=lambda x: get_sort_key(x[1]))
        
        # Log the result with detailed info
        self.st_log_message(f"\nSorted order for {len(sorted_pages)} pages:")
        for idx, (page_num, products) in enumerate(sorted_pages, 1):
            # Show each product with family and qty
            product_details = []
            for p in products:
                family_name = {0: "Oil", 1: "Potli", 2: "Varico"}.get(p[0], "Other")
                product_details.append(f"{family_name} qty {p[1]}")
            details_str = " | ".join(product_details)
            self.st_log_message(f"  {idx}. Page {page_num + 1}: {details_str}")
        
        return sorted_pages



    def _process_shopify_updates(self, base_url, token):
        headers = {
            "X-Shopify-Access-Token": token,
            "Content-Type": "application/json"
        }
        
        updated_ids = []
        failed_ids = []
        
        total = len(self.courier_orders)
        
        for index, item in enumerate(self.courier_orders):
            order_id = str(item.get('order_id', '')).strip()
            
            # Skip if no order ID (explicit user request: "updates should only happen for orders with order id")
            if not order_id:
                continue
                
            try:
                # 1. Search for the order ID
                # We assume the user inputs the "Order Name" (e.g. 1001) which matches 'name' or 'order_number' in Shopify
                # The API allows searching by name.
                search_url = f"{base_url}/admin/api/2023-10/orders.json?name={order_id}&status=any"
                resp = requests.get(search_url, headers=headers)
                
                if resp.status_code == 200:
                    orders = resp.json().get("orders", [])
                    target_order = None
                    
                    # Exact Match Check
                    for o in orders:
                        # Match name (e.g. "#1001" or "1001")
                        if str(o.get('order_number')) == order_id or str(o.get('name')) == order_id or str(o.get('name')) == f"#{order_id}":
                            target_order = o
                            break
                    
                    if target_order:
                        shopify_id = target_order.get('id')
                        current_note = target_order.get('note') or ""
                        
                        today_str = datetime.date.today().strftime("%d-%m-%Y")
                        comment = f"Shipped Via ST courier {today_str}"
                        
                        # Avoid duplicate comments (Check for base message to prevent multi-date duplication if processed twice)
                        if "Shipped Via ST courier" in current_note:
                            updated_ids.append(order_id) # Already done
                            continue
                            
                        new_note = f"{current_note}\n{comment}".strip()
                        
                        # 2. Update the order
                        update_url = f"{base_url}/admin/api/2023-10/orders/{shopify_id}.json"
                        payload = {
                            "order": {
                                "id": shopify_id,
                                "note": new_note
                            }
                        }
                        
                        upd_resp = requests.put(update_url, json=payload, headers=headers)
                        if upd_resp.status_code == 200:
                            updated_ids.append(order_id)
                        else:
                            print(f"Failed to update {order_id}: {upd_resp.text}")
                            failed_ids.append(order_id)
                    else:
                        print(f"Order {order_id} not found in Shopify")
                        failed_ids.append(order_id)
                else:
                    print(f"Search failed for {order_id}: {resp.status_code}")
                    failed_ids.append(order_id)
                    
            except Exception as e:
                print(f"Error processing {order_id}: {e}")
                failed_ids.append(order_id)
                
        # Report results
        msg = f"Processed {total} orders.\nSuccess: {len(updated_ids)}\nFailed: {len(failed_ids)}"
        if failed_ids:
            msg += f"\nFailed IDs: {', '.join(failed_ids)}"
            
        self.root.after(0, lambda: messagebox.showinfo("Shopify Update Report", msg))

    def open_settings(self):
        settings_win = tk.Toplevel(self.root)
        settings_win.title("Settings")
        settings_win.configure(bg=self.colors['surface'])
        settings_win.transient(self.root)
        settings_win.resizable(False, False)

        body = tk.Frame(settings_win, bg=self.colors['surface'])
        body.pack(fill='both', expand=True, padx=20, pady=16)
        body.columnconfigure(0, minsize=420)

        sections = (
            ("Shiprocket", (("Email", "email", ""), ("Password", "password", "*"))),
            ("Shopify", (("Store URL (e.g. my-store.myshopify.com)", "shopify_url", ""),
                         ("Access token", "shopify_token", "*"))),
        )
        field_vars = {}
        row = 0
        for section, fields in sections:
            self.make_label(body, section, font='heading').grid(row=row, column=0, sticky='w', pady=(8 if row else 0, 6))
            row += 1
            for label, key, show in fields:
                self.make_label(body, label, font='small', fg='muted').grid(row=row, column=0, sticky='w')
                field_vars[key] = tk.StringVar(value=self.shiprocket_config.get(key, ""))
                ttk.Entry(body, textvariable=field_vars[key], show=show).grid(row=row + 1, column=0, sticky='we', pady=(2, 8))
                row += 2

        def save():
            for key, variable in field_vars.items():
                self.shiprocket_config[key] = variable.get().strip()
            self.save_config()
            settings_win.destroy()
            messagebox.showinfo("Saved", "Settings saved successfully.")

        buttons = tk.Frame(body, bg=self.colors['surface'])
        buttons.grid(row=row, column=0, sticky='e', pady=(8, 0))
        ttk.Button(buttons, text="Cancel", command=settings_win.destroy).pack(side='left', padx=(0, 10))
        ttk.Button(buttons, text="Save", style='Accent.TButton', command=save).pack(side='left')

    def fetch_shiprocket_details(self):
        order_key = self.c_order_id.get().strip()
        if not order_key:
            messagebox.showwarning("Required", "Please enter an Order ID")
            return
            
        self._trigger_fetch(order_key, search_type="order_id")

    def fetch_shiprocket_by_phone(self):
        phone_key = self.c_phone.get().strip()
        if not phone_key:
            messagebox.showwarning("Required", "Please enter a Phone Number")
            return
            
        self._trigger_fetch(phone_key, search_type="phone")

    def _trigger_fetch(self, search_key, search_type):
        email = self.shiprocket_config.get("email")
        password = self.shiprocket_config.get("password")
        
        if not email or not password:
            messagebox.showerror("Configuration Error", "Please configure Shiprocket settings first.")
            self.open_settings()
            return
            
        threading.Thread(target=self._fetch_sr_thread, args=(email, password, search_key, search_type)).start()

    def _auth_shiprocket(self, email, password):
        url = "https://apiv2.shiprocket.in/v1/external/auth/login"
        payload = {"email": email, "password": password}
        try:
            resp = requests.post(url, json=payload)
            if resp.status_code == 200:
                token = resp.json().get("token")
                self.shiprocket_config["token"] = token
                self.save_config()
                return token
        except Exception as e:
            print(f"Auth failed: {e}")
        return None

    def _fetch_sr_thread(self, email, password, search_key, search_type="order_id"):
        try:
            token = self.shiprocket_config.get("token")
            # If no token, or if previous request fails (assumed expired), try to login
            if not token:
                token = self._auth_shiprocket(email, password)
                if not token:
                    self.root.after(0, lambda: messagebox.showerror("Auth Error", "Failed to login to Shiprocket."))
                    return

            # Search Order
            headers = {"Authorization": f"Bearer {token}"}
            url = f"https://apiv2.shiprocket.in/v1/external/orders?search={search_key}"
            
            response = requests.get(url, headers=headers)
            # print(response.text) # Debug

            # If 401 Unauthorized, token expired. Retry once.
            if response.status_code == 401:
                token = self._auth_shiprocket(email, password)
                if token:
                    headers = {"Authorization": f"Bearer {token}"}
                    response = requests.get(url, headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                data_list = data.get("data", [])
                
                target_order = None
                
                if search_type == "order_id":
                    # Find exact match
                    for order in data_list:
                        if (str(order.get("channel_order_id")) == search_key or 
                            str(order.get("id")) == search_key):
                            target_order = order
                            break
                    # Fuzzy fallback
                    if not target_order and data_list:
                        for order in data_list:
                             if search_key in str(order.get("channel_order_id", "")):
                                 target_order = order
                                 break
                                 
                elif search_type == "phone":
                    # Filter for phone match if needed? Or just take the latest from the search results
                    # The search endpoint is generic. It usually returns orders matching the term.
                    # We want the LATEST one. 
                    # Usually `data_list` is paginated. We assume [0] is latest or we sort.
                    if data_list:
                        # Sort by ID descending (assuming higher ID = newer) or created_at
                        # Let's try to sort by 'id' desc
                        data_list.sort(key=lambda x: x.get('id', 0), reverse=True)
                        target_order = data_list[0]

                if target_order:
                    self.root.after(0, self._populate_sr_data, target_order)
                else:
                    self.root.after(0, lambda: messagebox.showinfo("Not Found", f"No order found for {search_key}"))
            else:
                self.root.after(0, lambda: messagebox.showerror("API Error", f"Failed to fetch: {response.status_code}"))
                
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Error", f"Connection failed: {str(e)}"))

    def _populate_sr_data(self, order):
        # Debug: Print full order data
        print("Shiprocket Order Data:", json.dumps(order, indent=2))

        # Extract Address
        fname = order.get("customer_name", "")
        addr1 = order.get("customer_address", "")
        addr2 = order.get("customer_address_2", "")
        city = order.get("customer_city", "")
        state = order.get("customer_state", "")
        pincode = order.get("customer_pincode", "")
        country = order.get("customer_country", "")
        
        lines = [fname]
        if addr1: lines.append(addr1)
        if addr2: lines.append(addr2)
        
        loc_parts = []
        if city: loc_parts.append(city)
        if state: loc_parts.append(state)
        if pincode: loc_parts.append(pincode)
        
        if loc_parts: lines.append(", ".join(loc_parts))
        if country: lines.append(country)
        
        full_address = "\n".join(lines)
        
        # Phone
        phone = order.get("customer_phone", "")
        
        # Phone Alternates
        if not phone or "xxxx" in str(phone).lower():
            alternates = [
                order.get("billing_phone"),
                order.get("shipping_phone"),
                order.get("pickup_phone"),
                order.get("phone")
            ]
            for p in alternates:
                if p and "xxxx" not in str(p).lower():
                    phone = p
                    break
        
        # Items
        items = []
        for product in order.get("products", []):
            name = product.get("name")
            qty = product.get("quantity")
            items.append(f"{name} x{qty}")
            
        items_str = ", ".join(items)
        
        # Update UI - ensure to set Order ID if fetched by phone
        self.c_order_id.delete(0, tk.END)
        self.c_order_id.insert(0, str(order.get("channel_order_id") or order.get("id")))
        
        self.c_phone.delete(0, tk.END)
        self.c_phone.insert(0, str(phone))
        
        self.c_items.delete(0, tk.END)
        self.c_items.insert(0, items_str)
        
        self.c_address.delete("1.0", tk.END)
        self.c_address.insert("1.0", full_address)
        
        # messagebox.showinfo("Success", "Order details fetched from Shiprocket!")

    def add_courier_order(self):
        order_id = self.c_order_id.get().strip()
        phone = self.c_phone.get().strip()
        items = self.c_items.get().strip()
        address = self.c_address.get("1.0", tk.END).strip()
        
        if not order_id or not address:
            messagebox.showwarning("Missing Info", "Order ID and Address are required.")
            return

        self.courier_orders.append({
            'order_id': order_id,
            'phone': phone,
            'items': items,
            'address': address
        })
        
        self.tree.insert('', tk.END, values=(order_id, phone, items, address.replace('\n', ', ')))
        
        # Clear inputs
        self.c_order_id.delete(0, tk.END)
        self.c_phone.delete(0, tk.END)
        self.c_items.delete(0, tk.END)
        self.c_address.delete("1.0", tk.END)
        self.c_order_id.focus()

    def delete_courier_order(self):
        selected = self.tree.selection()
        if not selected:
            return
            
        for item in selected:
            values = self.tree.item(item)['values']
            # Remove from internal list (simplistic match)
            self.courier_orders = [o for o in self.courier_orders if str(o['order_id']) != str(values[0])]
            self.tree.delete(item)

    def resource_path(self, relative_path):
        """ Get absolute path to resource, works for dev and for PyInstaller """
        try:
            # PyInstaller creates a temp folder and stores path in _MEIxxxxxx
            base_path = sys._MEIPASS
        except Exception:
            base_path = os.path.abspath(".")
            
        return os.path.join(base_path, relative_path)

    def generate_courier_labels(self):
        if not self.courier_orders:
            messagebox.showinfo("Empty Queue", "No orders to process.")
            return
            
        # Generate filename: ManualLabel-Today'sDate-Unique5Digit.pdf
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        unique_id = random.randint(10000, 99999)
        filename = f"ManualLabel-{today_str}-{unique_id}.pdf"
        
        # Ensure it saves in current directory or documents? User said "create the label", implying current dir is fine.
        filename = os.path.abspath(filename)
            
        # Load logo data once for optimization
        logo_data = None
        # Use resource_path to find the bundled logo
        logo_path = self.resource_path("Logo.png")
        if os.path.exists(logo_path):
            try:
                with open(logo_path, "rb") as f:
                    logo_data = f.read()
            except Exception as e:
                print(f"Failed to load logo: {e}")
        else:
             print(f"Logo not found at {logo_path}")

        try:
            doc = fitz.open()
            from_address = "From:\nTulir Naturals\nEdaikazhinadu, kadapakkam\ncheyyur Taluk, Chengalpat district\n603304\nPh: 8778469045"
            
            for order in self.courier_orders:
                is_4x4 = self.courier_4x4_var.get()
                
                # Dimensions
                # 4x6: 288 x 432
                # 4x4: 288 x 288
                page_height = 288 if is_4x4 else 432
                
                page = doc.new_page(width=288, height=page_height)
                
                # Draw Box
                rect = fitz.Rect(10, 10, 278, page_height - 10)
                page.draw_rect(rect)
                
                y = 15
                if logo_data:
                    # Centered Logo
                    # Dynamic sizing based on format - Reduced sizes as per request
                    logo_h = 35 if is_4x4 else 50
                    # x starts at (288-100)/2 = 94. Ends at 194.
                    
                    logo_rect = fitz.Rect(94, 10, 194, 10 + logo_h)
                    page.insert_image(logo_rect, stream=logo_data, keep_proportion=True)
                    
                    y = 10 + logo_h + 2 if is_4x4 else 10 + logo_h + 5
                    
                    # Centered Bold Text
                    text_h = 25 if is_4x4 else 30
                    text_size = 14 if is_4x4 else 18
                    
                    text_rect = fitz.Rect(0, y, 288, y + text_h)
                    page.insert_textbox(text_rect, "Tulir Naturals", 
                                      fontname="hebo", fontsize=text_size,
                                      color=(0.1, 0.35, 0.1),
                                      align=1) # 1 = Center
                    y += text_h - 5 # Tighter spacing after title 
                else:
                    # Fallback text only
                    y = 30
                    page.insert_text((20, y), "TULIR NATURALS", fontname="helv", fontsize=14)
                    y += 25
                
                # Divider Line
                page.draw_line((10, y), (278, y))
                y += 10 if is_4x4 else 20
                
                # Order Details
                page.insert_text((20, y), f"Order ID: {order['order_id']}", fontname="helv", fontsize=10)
                y += 12 if is_4x4 else 15
                
                if order['items']:
                    # Simple wrap for items if needed, or just cut off
                    # For 4x4 we might need smaller font for long items
                    item_font_size = 8 if is_4x4 else 10
                    page.insert_text((20, y), f"Items: {order['items']}", fontname="helv", fontsize=item_font_size)
                    y += 15 if is_4x4 else 20
                
                page.draw_line((10, y), (278, y))
                y += 10 if is_4x4 else 20
                
                # To Address
                # 'hebo' is the PyMuPDF code for Helvetica-Bold
                page.insert_text((20, y), "To:", fontname="hebo", fontsize=11)
                y += 12 if is_4x4 else 15
                
                # Split address into lines
                addr_lines = order['address'].split('\n')
                for line in addr_lines:
                    page.insert_text((25, y), line, fontname="helv", fontsize=10)
                    y += 10 if is_4x4 else 12
                
                # Phone
                phone_val = str(order['phone'])
                if phone_val and "xxxx" not in phone_val.lower():
                    y += 5
                    page.insert_text((25, y), f"Ph: {phone_val}", fontname="hebo", fontsize=10)
                    y += 15 if is_4x4 else 20
                
                # Spacer and From Address
                # For 4x4, we need to be careful not to overflow
                # We enforce a bottom area for From Address
                
                # Compact From Address for 4x4
                final_from_address = from_address
                if is_4x4:
                    # Compact to fewer lines
                    # From: Tulir Naturals
                    # Address lines combined
                    final_from_address = "From: Tulir Naturals\nEdaikazhinadu, kadapakkam\ncheyyur Taluk, Chengalpat district - 603304\nPh: 8778469045"
                
                # Calculate required height approx: 4 lines * 9pts = 36pts
                # Start higher up
                from_area_height = 55 if is_4x4 else 70
                from_y_start = page_height - from_area_height if is_4x4 else max(y, 250)
                
                line_y = from_y_start
                 
                page.draw_line((10, line_y), (278, line_y))
                
                from_text_y = line_y + 10 if is_4x4 else line_y + 15
                from_font_size = 8 if is_4x4 else 9
                
                for line in final_from_address.split('\n'):
                    page.insert_text((20, from_text_y), line, fontname="helv", fontsize=from_font_size)
                    from_text_y += 10 if is_4x4 else 12
                
            # Save compressed
            # Save to Downloads folder
            downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")
            # filename is already generated above
            full_path = os.path.join(downloads_path, filename)
            
            doc.save(full_path, garbage=4, deflate=True)
            doc.close()
            # messagebox.showinfo("Success", "Labels generated successfully!")
            
            # Auto-open
            try:
                os.startfile(full_path)
            except Exception:
                import webbrowser
                webbrowser.open(full_path)
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to generate PDF: {e}")
        
    def show_product_summary(self, page, marked_pages, unrecognized_pages):
        """Show sorted, needs-check and per-product page counts for the ST and Delhivery tabs."""
        family_counts = defaultdict(lambda: defaultdict(int))
        for _, products in marked_pages:
            for family_code, qty, _ in products:
                family_counts[{0: 'Oil', 1: 'Potli', 2: 'Varico'}.get(family_code, 'Other')][qty] += 1

        tiles = [("Labels sorted", len(marked_pages), "", 'normal')]
        if unrecognized_pages:
            tiles.append(("Need checking", len(unrecognized_pages), "at end of PDF", 'warning'))
        for family, counts in family_counts.items():
            tiles.append((family, sum(counts.values()), self.format_qty_counts(counts), 'normal'))
        self.show_tiles(page, tiles)

    def format_qty_counts(self, counts):
        return "   ".join(f"{qty}x: {count}" if qty != 'more' else f"4+: {count}"
                          for qty, count in counts.items() if count > 0)

    def display_statistics(self, oil_counts, potli_counts, marked_pages, unmarked_pages):
        """Display label and product counts as summary tiles"""
        tiles = [("Labels with SKU", len(marked_pages), "", 'normal'),
                 ("Pages without SKU", len(unmarked_pages), "", 'normal')]
        for title, counts in (("Oil", oil_counts), ("Potli", potli_counts)):
            if sum(counts.values()):
                tiles.append((title, sum(counts.values()), self.format_qty_counts(counts), 'normal'))
        self.show_tiles(self.labels_page, tiles)

    def log_message(self, message):
        """Add message to log"""
        self.root.after(0, self.append_log, self.labels_page, message)

    def process_pdf(self):
        self.start_processing(self.labels_page, self._process_pdf_thread, self.is_4x4_var.get())
    
    # Include all the optimized processing methods
    def format_product_label(self, product_name: str, qty: int = 1) -> str:
        """Return the compact family marker used for page labeling.

        Examples:
            "OIL", "OILX2", "POTLI", "POTLIX2", "ROLLONX3"
        """
        family = str(product_name).strip().upper()
        if family == "UNKNOWN PRODUCT":
            return family if qty <= 1 else f"{family}X{qty}"

        if qty > 1:
            return f"{family}X{qty}"
        return family

    def get_qty_from_label(self, label_text: str) -> int:
        """Extract quantity from compact product labels like OILX2 or POTLIX3."""
        match = re.search(r'X(\d+)$', str(label_text).strip().upper())
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                return 1
        return 1

    def extract_skus_from_page(self, lines: List[str]) -> List[Tuple[str, str]]:
        """Optimized SKU extraction using pre-compiled regex"""
        sku_labels = []
        i = 0
        lines_count = len(lines)
        
        while i < lines_count:
            line = lines[i]
            sku_match = self.sku_pattern.search(line)
            
            if sku_match and not sku_match.group(1).endswith('-'):
                sku = sku_match.group(1)
                qty = 1
                
                if i + 1 < lines_count:
                    qty_match = self.qty_pattern.search(lines[i + 1])
                    if qty_match:
                        qty = int(qty_match.group(1))
                
                product_name = self.sku_map.get(sku, "Unknown Product")
                label_text = f"→ {product_name}x{qty}" if qty > 1 else f"→ {product_name}"
                sku_labels.append((sku, label_text))
                i += 2
                
            elif "SKU:" in line and i + 1 < lines_count:
                sku_prefix = line.replace("SKU:", "").strip()
                sku_suffix = lines[i + 1].strip()
                
                if sku_prefix and sku_suffix and not sku_prefix.endswith("-") and not sku_suffix.startswith("-"):
                    sku_full = f"{sku_prefix}-{sku_suffix}"
                else:
                    sku_full = sku_prefix + sku_suffix
                
                sku = sku_full.replace(" ", "")
                qty = 1
                
                if i + 2 < lines_count:
                    qty_match = self.qty_pattern.search(lines[i + 2])
                    if qty_match:
                        qty = int(qty_match.group(1))
                
                product_name = self.sku_map.get(sku, "Unknown Product")
                label_text = f"→ {product_name}x{qty}" if qty > 1 else f"→ {product_name}"
                sku_labels.append((sku, label_text))
                i += 3
            else:
                i += 1
        
        return sku_labels
    
    def count_products(self, sku_labels: List[Tuple[str, str]]) -> Tuple[Dict, Dict]:
        """Optimized product counting"""
        oil_counts = defaultdict(int)
        potli_counts = defaultdict(int)
        
        for sku, label_text in sku_labels:
            product_name = self.sku_map.get(sku, "Unknown Product")
            
            if "x" in label_text:
                qty = int(label_text.split("x")[1])
            else:
                qty = 1
            
            if product_name == "OIL":
                if qty <= 3:
                    oil_counts[qty] += 1
                else:
                    oil_counts['more'] += 1
            elif product_name == "Potli":
                if qty <= 3:
                    potli_counts[qty] += 1
                else:
                    potli_counts['more'] += 1
        
        return dict(oil_counts), dict(potli_counts)
    
    def process_special_skus(self, sku_labels: List[Tuple[str, str]], page_num: int) -> Tuple[List[str], Dict]:
        """Handle special SKU logic"""
        final_labels = []
        skipped_special_skus = defaultdict(list)
        skus_on_page = [sku for sku, _ in sku_labels]
        
        for sku, label_text in sku_labels:
            if sku == "TN0001":
                if "x" in label_text or len(skus_on_page) > 1:
                    final_labels.append(label_text)
                else:
                    skipped_special_skus["TN0001"].append({
                        "page": page_num, "qty": 1, "skus_on_page": skus_on_page
                    })
            elif sku == "TS-NLT5-CZ47":
                if "x" in label_text or len(skus_on_page) > 1:
                    final_labels.append(label_text)
                else:
                    skipped_special_skus["TS-NLT5-CZ47"].append({
                        "page": page_num, "qty": 1, "skus_on_page": skus_on_page
                    })
            else:
                final_labels.append(label_text)
        
        return final_labels, dict(skipped_special_skus)
    
    def sort_labels_optimized(self, labels: List[str]) -> List[str]:
        """Optimized label sorting"""
        def get_priority(label: str) -> Tuple[int, str]:
            raw = label.replace('→ ', '').strip().upper()
            normalized = raw.replace(' ', '')

            # detect trailing quantity marker like X2, X3
            qty = 1
            m = __import__('re').search(r'X(\d+)$', normalized)
            if m:
                try:
                    qty = int(m.group(1))
                except ValueError:
                    qty = 1

            # Oil family (catch names like 'Tulir Naturals Oil 100ml')
            if 'OIL' in normalized:
                if qty == 1:
                    return (1, normalized)
                if qty == 2:
                    return (2, normalized)
                if qty == 3:
                    return (3, normalized)
                return (4, normalized)

            # Potli family
            if 'POTLI' in normalized:
                if qty == 1:
                    return (5, normalized)
                if qty == 2:
                    return (6, normalized)
                if qty == 3:
                    return (7, normalized)
                return (8, normalized)

            # Rollon family
            if 'ROLLON' in normalized:
                if qty == 1:
                    return (9, normalized)
                if qty == 2:
                    return (10, normalized)
                return (11, normalized)

            return (99, normalized)
        
        return sorted(labels, key=get_priority)
    
    def group_pages_optimized(self, marked_pages: List[Tuple[int, str]], 
                            unmarked_pages: List[int], 
                            skipped_special_skus: Dict) -> List[Tuple[int, str]]:
        """Optimized page grouping"""
        marked_dict = dict(marked_pages)
        skipped_pages = set()
        
        for entries in skipped_special_skus.values():
            for entry in entries:
                skipped_pages.add(entry["page"])
        
        grouped_pairs = []
        used_pages = set()
        
        for page in unmarked_pages:
            next_page = page + 1
            if (next_page in marked_dict and 
                page not in skipped_pages and 
                next_page not in skipped_pages):
                grouped_pairs.append((page, next_page))
                used_pages.update([page, next_page])
        
        remaining_marked = [(i, label) for i, label in marked_pages if i not in used_pages]
        remaining_unmarked = [i for i in unmarked_pages if i not in used_pages]
        
        single_product_pages = []
        mixed_product_pages = []
        
        for i, label_text in remaining_marked:
            if " | " in label_text:
                mixed_product_pages.append((i, label_text))
            else:
                single_product_pages.append((i, label_text))
        
        page_groups = defaultdict(list)
        for i, label_text in single_product_pages:
            normalized_label = label_text.replace('→ ', '').replace(' ', '').upper()
            page_groups[normalized_label].append((i, label_text))
        
        final_order = []
        final_order.extend([(i, None) for i in remaining_unmarked])
        
        for group in self.group_order:
            labels_to_remove = []
            for label in sorted(page_groups.keys()):
                if label.startswith(group):
                    final_order.extend(page_groups[label])
                    labels_to_remove.append(label)
            for label in labels_to_remove:
                del page_groups[label]
        
        for label in sorted(page_groups.keys()):
            final_order.extend(page_groups[label])
        
        for no_sku, sku_page in grouped_pairs:
            final_order.extend([(no_sku, None), (sku_page, marked_dict[sku_page])])
        
        final_order.extend(mixed_product_pages)
        
        return final_order
        
    def _process_pdf_thread(self, input_path, output_path, crop_bottom_enabled=False):
        try:
            self.log_message("Starting PDF processing...")
            
            doc = self.open_pdf_in_memory(input_path)
            total_pages = len(doc)
            self.log_message(f"Opened PDF with {total_pages} pages")
            
            marked_pages = []
            unmarked_pages = []
            all_skipped_special_skus = defaultdict(list)
            total_oil_counts = defaultdict(int)
            total_potli_counts = defaultdict(int)
            
            self.log_message("Processing pages...")
            
            for i, page in enumerate(doc):
                self.report_progress(self.labels_page, i + 1, total_pages * 2, f"Reading page {i + 1} of {total_pages}")
                if i % 25 == 0 or i == total_pages - 1:
                    self.log_message(f"Processing page {i+1}/{total_pages}")
                
                text = page.get_text()
                lines = text.splitlines()
                
                sku_labels = self.extract_skus_from_page(lines)
                
                if not sku_labels:
                    unmarked_pages.append(i)
                    continue

                label_text = " | ".join([label for _, label in sku_labels])
                marked_pages.append((i, label_text))
                
                oil_counts, potli_counts = self.count_products(sku_labels)
                for k, v in oil_counts.items():
                    total_oil_counts[k] += v
                for k, v in potli_counts.items():
                    total_potli_counts[k] += v
            
            self.root.after(0, self.display_statistics, total_oil_counts, total_potli_counts, marked_pages, unmarked_pages)
            
            # Process special SKUs logic
            final_page_order = marked_pages.copy()
            all_skipped_special_skus = defaultdict(list)
            
            for i, label_text in marked_pages:
                sku = label_text.split('→')[-1].strip()
                if sku in ["TN0001", "TS-NLT5-CZ47"]:
                    final_labels, skipped_special_skus = self.process_special_skus(marked_pages, i)
                    final_page_order = [(i, lbl) for i, lbl in final_page_order if i not in skipped_special_skus]
                    final_page_order.insert(0, (i, final_labels[0]))  # Prioritize the special SKU label
                    all_skipped_special_skus.update(skipped_special_skus)
            
            # Group remaining pages
            grouped_order = self.group_pages_optimized(final_page_order, unmarked_pages, all_skipped_special_skus)
            
            self.log_message("Creating final PDF...")
            self.reorder_pages(doc, [page_num for page_num, _ in grouped_order])

            for step, (page, (_, label_text)) in enumerate(zip(doc, grouped_order), 1):
                self.report_progress(self.labels_page, total_pages + step, total_pages * 2, f"Marking label {step} of {total_pages}")
                if label_text:
                    page.insert_text(
                        fitz.Point(5, 250),
                        label_text,
                        fontname="Courier-Bold",
                        fontsize=12,
                        color=(1, 0, 0)
                    )
            
            # Handle cropping for 4x4 labels
            if crop_bottom_enabled and len(grouped_order) > 0:
                self.log_message("Cropping bottom 50mm for 4x4 label...")
                for i, (page_num, _) in enumerate(grouped_order):
                    if i < len(grouped_order) - 1:  # Don't crop the last page
                        page = doc[i]
                        rect = page.rect
                        # Crop 50mm from the bottom
                        crop_rect = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y1 - 50 * fitz.mupdf.PIXELSPERMILLIMETER)
                        page.set_cropbox(crop_rect)
            
            doc.save(output_path, garbage=4, deflate=True)
            doc.close()

            self.log_message("PDF processing completed successfully!")
            self.root.after(0, self.finish_processing, self.labels_page, output_path, total_pages)
        
        except Exception as e:
            self.log_message(f"ERROR: {e}")
            self.root.after(0, self.fail_processing, self.labels_page, e)


def main():
    """Launch the Shiprocket Label Processor GUI."""
    root = tk.Tk()
    app = WindowsStylePDFProcessor(root)
    root.mainloop()


if __name__ == "__main__":
    main()
