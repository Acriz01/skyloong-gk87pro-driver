"""選擇按鍵功能的面板（清單＋搜尋、組合鍵、巨集、空白鍵長按）。

FunctionPicker 是按鍵設定頁右邊那塊四個分頁的面板；PickerDialog 是旋鈕頁按「變更」時跳出的同一個面板。
使用者選好後呼叫 on_apply(功能數值, 巨集設定)，巨集設定只在選巨集時才有（{'GUID','Repeats','StopMode'}）。
功能清單的分組在 build_tree_data()；每個功能的名稱和說明來自 catalog.describe()。
"""
import tkinter as tk
from tkinter import ttk

from .. import catalog as C
from .. import macros as M
from . import theme as T
from ..i18n import _t


def _basic(code):
    """HID 鍵碼 → 一般按鍵的功能數值。"""
    return 0x02000000 | (code << 8)


def build_tree_data():
    """功能清單的分組：[(大類, [(小類, [功能數值…])])]。想調整清單的排列就改這裡。"""
    letters = [_basic(0x04 + i) for i in range(26)]
    digits = [_basic(0x1E + i) for i in range(10)]
    f1 = [_basic(0x3A + i) for i in range(12)]
    f13 = [_basic(0x68 + i) for i in range(12)]
    edit = [_basic(c) for c in (0x29, 0x2B, 0x39, 0x2C, 0x28, 0x2A, 0x49, 0x4C, 0x4A, 0x4D, 0x4B, 0x4E, 0x52,
                                 0x51, 0x50, 0x4F, 0x46, 0x47, 0x48, 0x65)]
    sym = [_basic(c) for c in (0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38)]
    mods = [0x02000000 | m for m in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80)]
    pad = [_basic(c) for c in (0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x62, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x5E, 0x5F,
                                0x60, 0x61, 0x63, 0x67, 0x85)]
    intl = [_basic(c) for c in (0x64, 0x32, 0x87, 0x88, 0x89, 0x8A, 0x8B, 0x90, 0x91, 0x9C)]
    media_off = [0x03000000 | u for u, v in C.CONSUMER.items() if v[3] and u in (0xCD, 0xB7, 0xB6, 0xB5, 0xE9, 0xEA,
                                                                                    0xE2, 0x183, 0xCC)]
    sysweb = [0x03000000 | u for u in (0x224, 0x225, 0x227, 0x22A, 0x223, 0x18A, 0x194, 0x192)]
    media_exp = [0x03000000 | u for u, v in C.CONSUMER.items() if not v[3]]
    data = [
        (_t('一般按鍵'), [(_t('字母'), letters), (_t('數字'), digits), (_t('功能鍵 F1～F12'), f1),
                   (_t('功能鍵 F13～F24（適合給軟體當專屬快捷鍵）'), f13), (_t('編輯與移動'), edit), (_t('符號'), sym),
                   (_t('修飾鍵（Ctrl、Shift、Alt、Win）'), mods), (_t('數字鍵盤'), pad), (_t('其他語系的鍵'), intl)]),
    ]
    sc = []
    for grp, items in C.SHORTCUTS:
        sc.append((grp, [v for v, _, _ in items]))
    data.append((_t('常用快捷鍵'), sc))
    data.append((_t('多媒體與系統'), [(_t('音樂／影片'), media_off), (_t('瀏覽器與系統程式'), sysweb),
                              (_t('實驗性（官方清單沒有）'), media_exp)]))
    data.append((_t('滑鼠'), [(_t('滑鼠按鍵'), [0x01010000 | b for b in C.MOUSE])]))
    data.append((_t('背光控制'), [(_t('背光'), list(C.LIGHT))]))
    data.append((_t('切換層'), [(_t('板載層'), list(C.LAYER))]))
    data.append((_t('停用'), [(_t('停用'), [C.DISABLED])]))
    return data


TREE_DATA = None      # 第一次建立面板時才產生，之後共用


class FunctionPicker(ttk.Frame):
    """選功能的面板。換一顆鍵時，頁面會呼叫 configure_for() 和 load_current() 更新內容。"""

    def __init__(self, master, app, on_apply):
        ttk.Frame.__init__(self, master)
        global TREE_DATA
        if TREE_DATA is None:
            TREE_DATA = build_tree_data()
        self.app = app
        self.on_apply = on_apply
        self.mac = False
        self.fn_layer = False
        self.is_space = False
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill='both', expand=True)
        self._build_list()
        self._build_combo()
        self._build_macro()
        self._build_space()

    # ------------------------------------------------------------ 清單
    def _build_list(self):
        f = ttk.Frame(self.nb, padding=T.px(6))
        self.nb.add(f, text=_t('功能清單'))
        top = ttk.Frame(f)
        top.pack(fill='x')
        ttk.Label(top, text=_t('搜尋')).pack(side='left')
        self.q = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.q)
        e.pack(side='left', fill='x', expand=True, padx=6)
        T.Tooltip(e, _t('例如：音量、複製、截圖、Ctrl、F13'))
        self.q.trace_add('write', lambda *a: self._fill())
        # 「套用」那一列先放在最下面：視窗矮的時候縮的是清單，按鈕一定看得到
        bot = ttk.Frame(f)
        bot.pack(side='bottom', fill='x', pady=(6, 0))
        ttk.Button(bot, text=_t('套用'), style='Accent.TButton', command=self._apply_tree).pack(side='right')
        mid = ttk.Frame(f)
        mid.pack(fill='both', expand=True, pady=(6, 0))
        self.tree = ttk.Treeview(mid, show='tree', height=6, selectmode='browse')
        vs = ttk.Scrollbar(mid, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side='left', fill='both', expand=True)
        vs.pack(side='left', fill='y')
        self.tree.bind('<Double-1>', lambda e: self._apply_tree())
        self.tree.bind('<Return>', lambda e: self._apply_tree())
        self.tree.bind('<<TreeviewSelect>>', lambda e: self._show_desc())
        self.desc = T.WrapTkLabel(bot, text=_t('選一個功能，再按「套用」或按兩下'), wrap_px=T.px(260), bg=T.PANEL,
                                  fg=T.MUTED, font=T.font(10), anchor='w')
        self.desc.pack(side='left', fill='x', expand=True)
        T.fit_width(self.desc)
        self._fill()

    def _fill(self):
        q = self.q.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        self._desc = {}
        for cat, groups in TREE_DATA:
            cat_id = None
            for grp, values in groups:
                rows = []
                for v in values:
                    f = C.describe(v, self.mac)
                    if q and q not in (f.name + f.desc + grp + cat).lower():
                        continue
                    rows.append((v, f.name, f.desc))
                if not rows:
                    continue
                if cat_id is None:
                    cat_id = self.tree.insert('', 'end', text=cat, open=bool(q))
                gid = self.tree.insert(cat_id, 'end', text=grp, open=bool(q))
                for v, text, desc in rows:
                    iid = self.tree.insert(gid, 'end', text=text, tags=('v%08X' % v,))
                    self._desc[iid] = desc

    def _show_desc(self):
        sel = self.tree.selection()
        if sel and sel[0] in self._desc:
            self.desc.configure(text=T.nb(self._desc[sel[0]]), fg=T.TEXT)
        elif sel:
            self.desc.configure(text=_t('點開分類，選裡面的功能'), fg=T.MUTED)

    def _apply_tree(self):
        sel = self.tree.selection()
        if not sel:
            return
        tags = self.tree.item(sel[0], 'tags')
        for t in tags:
            if t.startswith('v'):
                self.on_apply(int(t[1:], 16), None)
                return

    # ------------------------------------------------------------ 組合鍵
    def _mod_checks(self, parent, prefix):
        vars_ = {}
        row1 = ttk.Frame(parent)
        row1.pack(fill='x', pady=2)
        row2 = ttk.Frame(parent)
        row2.pack(fill='x', pady=2)
        for bit, name in C.MOD_BITS:
            v = tk.IntVar(value=0)
            vars_[bit] = v
            ttk.Checkbutton(row1 if bit < 0x10 else row2, text=name, variable=v,
                            command=lambda: self._combo_preview()).pack(side='left', padx=(0, 10))
        return vars_

    def _build_combo(self):
        f = ttk.Frame(self.nb, padding=T.px(8))
        self.nb.add(f, text=_t('組合鍵'))
        ttk.Label(f, text=_t('1. 勾選要一起按的修飾鍵'), style='Section.TLabel').pack(anchor='w')
        self.cmods = self._mod_checks(f, 'c')
        ttk.Label(f, text=_t('2. 選擇主要按鍵'), style='Section.TLabel').pack(anchor='w', pady=(8, 2))
        self.ckeys = C.basic_key_list()[:-8]
        row = ttk.Frame(f)
        row.pack(fill='x')
        ttk.Button(row, text=_t('套用'), style='Accent.TButton', command=self._apply_combo).pack(side='right',
                                                                                         padx=(4, 0))
        self.ckey = ttk.Combobox(row, state='readonly', values=[C.describe(v).name for v in self.ckeys], height=18,
                                 width=12)
        self.ckey.pack(side='left', fill='x', expand=True)
        self.ckey.bind('<<ComboboxSelected>>', lambda e: self._combo_preview())
        self.cprev = T.WrapLabel(f, text='', style='Muted.TLabel', width=40)
        self.cprev.pack(anchor='w', pady=6, fill='x')
        T.fit_width(self.cprev)
        T.wrap_label(f, _t('例子：勾 Ctrl、選字母 C，就是「複製」。按一下這顆鍵，等於同時按 Ctrl+C。'), width=40).pack(
            anchor='w', pady=(4, 0), fill='x')

    def _combo_value(self):
        i = self.ckey.current()
        if i < 0:
            return None
        mods = 0
        for bit, v in self.cmods.items():
            if v.get():
                mods |= bit
        return C.make_combo(mods, self.ckeys[i])

    def _combo_preview(self):
        v = self._combo_value()
        if v is None:
            self.cprev.configure(text='')
            return
        self.cprev.configure(text=_t('會送出：') + C.describe(v, self.mac).name)

    def _apply_combo(self):
        v = self._combo_value()
        if v is None:
            self.app.toast(_t('請先選主要按鍵'), 'warn')
            return
        self.on_apply(v, None)

    # ------------------------------------------------------------ 巨集
    def _build_macro(self):
        f = ttk.Frame(self.nb, padding=T.px(8))
        self.nb.add(f, text=_t('巨集'))
        self.mframe = f
        self.mnote = T.wrap_label(f, '', width=40)
        self.mnote.pack(anchor='w', fill='x', pady=(0, 4))
        row = ttk.Frame(f)
        row.pack(fill='x')
        self.mbtn = ttk.Button(row, text=_t('套用巨集'), style='Accent.TButton', command=self._apply_macro)
        self.mbtn.pack(side='right', padx=(4, 0))
        self.mcombo = ttk.Combobox(row, state='readonly', height=15, width=12)
        self.mcombo.pack(side='left', fill='x', expand=True)
        ttk.Label(f, text=_t('執行方式'), style='Section.TLabel').pack(anchor='w', pady=(8, 2))
        self.mstop = tk.IntVar(value=M.STOP_TIMES)
        r1 = ttk.Frame(f)
        r1.pack(fill='x')
        ttk.Radiobutton(r1, text=_t('按一下執行'), variable=self.mstop, value=M.STOP_TIMES).pack(side='left')
        self.mrep = tk.IntVar(value=1)
        ttk.Spinbox(r1, from_=1, to=255, width=5, textvariable=self.mrep).pack(side='left', padx=4)
        ttk.Label(r1, text=_t('次')).pack(side='left')
        ttk.Radiobutton(f, text=M.STOP_MODE_TEXT[M.STOP_RELEASE], variable=self.mstop,
                        value=M.STOP_RELEASE).pack(anchor='w')
        ttk.Radiobutton(f, text=M.STOP_MODE_TEXT[M.STOP_PRESS], variable=self.mstop,
                        value=M.STOP_PRESS).pack(anchor='w')
        r2 = ttk.Frame(f)
        r2.pack(fill='x', pady=(6, 0))
        ttk.Button(r2, text=_t('建立／編輯巨集…'), command=self._goto_macros).pack(side='left')
        T.wrap_label(f, _t('巨集存在鍵盤裡，不開本程式也能用。同一個巨集放在好幾顆鍵上時，'
                        '都會用第一次設定的執行方式（官方的規則）。'), width=40).pack(anchor='w', pady=(6, 0), fill='x')

    def _goto_macros(self):
        top = self.winfo_toplevel()
        if top is not self.app.root:      # 跳出視窗裡：先關掉
            top.destroy()
        self.app.show_page('macros')

    def load_current(self, value, macro=None):
        """把目前這顆鍵的設定帶進各分頁（改組合鍵、改巨集執行方式時不用從頭選）。"""
        if value is None:
            return
        kind = (value >> 24) & 0xFF
        # 組合鍵分頁
        if kind == 0x02 and value != C.DISABLED:
            mods = value & 0xFF
            code = (value >> 8) & 0xFF
            for bit, var in self.cmods.items():
                var.set(1 if mods & bit else 0)
            base = 0x02000000 | (code << 8)
            if code and base in self.ckeys:
                self.ckey.current(self.ckeys.index(base))
            else:
                self.ckey.set('')
            self._combo_preview()
        # 巨集分頁
        if value == C.MACRO and macro:
            guid = macro.get('GUID')
            for i, m in enumerate(getattr(self, '_mlist', [])):
                if m['GUID'] == guid:
                    self.mcombo.current(i)
                    break
            try:
                self.mstop.set(int(macro.get('StopMode') or M.STOP_TIMES))
                self.mrep.set(int(macro.get('Repeats') or 1))
            except (TypeError, ValueError):
                pass
        elif value != C.MACRO:
            self.mcombo.set('')
        # 空白鍵長按
        if kind == 0x0A and (value >> 16) & 0xFF == 0x0C:
            mods = value & 0xFF
            for bit, var in self.smods.items():
                var.set(1 if mods & bit else 0)
        # 切到對應的分頁
        if value == C.MACRO:
            self.nb.select(2)
        elif kind == 0x0A and (value >> 16) & 0xFF == 0x0C and self.is_space:
            self.nb.select(3)

    def refresh_macros(self):
        ms = sorted(self.app.store.macros().values(), key=lambda m: m['Name'])
        self._mlist = ms
        self.mcombo.configure(values=[_t('%s（%d 個動作）') % (m['Name'], len(m['Tasks'])) for m in ms])

    def _apply_macro(self):
        if self.fn_layer:
            return
        i = self.mcombo.current()
        if i < 0:
            self.app.toast(_t('請先選一個巨集（沒有的話按「建立／編輯巨集…」）'), 'warn')
            return
        m = self._mlist[i]
        probs = M.validate(m['Tasks'])
        hard = [p for p in probs if not p.startswith(_t('有按鍵按下後沒有放開'))]
        if hard:
            self.app.toast(_t('這個巨集有問題：') + hard[0], 'bad')
            return
        try:
            rep = int(self.mrep.get())
        except (ValueError, tk.TclError):
            rep = 1
        self.on_apply(C.MACRO, {'GUID': m['GUID'], 'Repeats': max(1, min(255, rep)), 'StopMode': self.mstop.get()})

    # ------------------------------------------------------------ 空白鍵
    def _build_space(self):
        f = ttk.Frame(self.nb, padding=T.px(8))
        self.nb.add(f, text=_t('空白鍵長按'))
        self.snote = T.wrap_label(f, '', width=40)
        self.snote.pack(anchor='w', fill='x')
        ttk.Label(f, text=_t('按住時變成'), style='Section.TLabel').pack(anchor='w', pady=(4, 2))
        self.smods = {}
        row1 = ttk.Frame(f)
        row1.pack(fill='x')
        row2 = ttk.Frame(f)
        row2.pack(fill='x')
        for bit, name in C.MOD_BITS:
            v = tk.IntVar(value=1 if bit == 0x02 else 0)
            self.smods[bit] = v
            ttk.Checkbutton(row1 if bit < 0x10 else row2, text=name, variable=v).pack(side='left', padx=(0, 10))
        self.sbtn = ttk.Button(f, text=_t('套用'), style='Accent.TButton', command=self._apply_space)
        self.sbtn.pack(anchor='w', pady=(6, 0))
        T.wrap_label(f, _t('輕點＝空白，按住＝勾選的修飾鍵。例如按住＝Shift：大拇指按住空白再按字母就是大寫，'
                        '輕點仍是空白。分離空白鍵的三段可以各自設定（官方只開放空白鍵使用這個功能）。'), width=40).pack(
            anchor='w', pady=(8, 0), fill='x')

    def _apply_space(self):
        if not self.is_space:
            return
        mods = 0
        for bit, v in self.smods.items():
            if v.get():
                mods |= bit
        if not mods:
            self.app.toast(_t('至少要勾一個修飾鍵'), 'warn')
            return
        self.on_apply(C.make_space_hold(mods), None)

    # ------------------------------------------------------------ 狀態
    def configure_for(self, fn_layer, mac, is_space):
        """依目前選的鍵調整：Fn 層不能放巨集、只有空白鍵能設長按、Mac 層快捷鍵名稱改用 Cmd。"""
        changed = mac != self.mac
        self.fn_layer, self.mac, self.is_space = fn_layer, mac, is_space
        if changed:
            self._fill()
        self.refresh_macros()
        if fn_layer:
            self.mnote.configure(text=T.nb(_t('Fn 層不能放巨集（官方驅動與韌體的限制）。請改在一般層設定。')))
            self.mbtn.state(['disabled'])
        else:
            self.mnote.configure(text=_t('把巨集放到這顆鍵上。巨集要先在「巨集」頁建立。'))
            self.mbtn.state(['!disabled'])
        if is_space:
            self.snote.configure(text=_t('這是空白鍵，可以設定長按功能。'))
            self.sbtn.state(['!disabled'])
        else:
            self.snote.configure(text=T.nb(_t('只有空白鍵（分離空白鍵的三段）能用這個功能，請先在鍵盤上點選空白鍵。')))
            self.sbtn.state(['disabled'])
        self._combo_preview()


class PickerDialog(tk.Toplevel):
    """跳出式的功能選擇（給旋鈕頁用）。"""

    def __init__(self, app, title, on_apply, fn_layer=False, mac=False, is_space=False, current=None):
        tk.Toplevel.__init__(self, app.root)
        self.title(title)
        self.configure(bg=T.PANEL)
        self.transient(app.root)
        w, h = T.px(520), min(T.px(580), max(T.px(400), app.root.winfo_height() - T.px(40)))
        r = app.root
        x = r.winfo_rootx() + max(0, (r.winfo_width() - w) // 2)
        y = r.winfo_rooty() + max(0, (r.winfo_height() - h) // 3)
        self.geometry('%dx%d+%d+%d' % (w, h, x, y))
        ttk.Label(self, text=title, style='Title.TLabel', padding=(10, 8)).pack(anchor='w')

        def done(v, macro):
            on_apply(v, macro)
            self.destroy()

        self.picker = FunctionPicker(self, app, done)
        self.picker.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.picker.configure_for(fn_layer, mac, is_space)
        if current:
            self.picker.load_current(*current)
        try:
            self.grab_set()
        except tk.TclError:
            pass
