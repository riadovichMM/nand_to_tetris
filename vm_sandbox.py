#!/usr/bin/env python3
"""
Песочница виртуальной машины nand2tetris (tkinter).

Вся память — один массив RAM[0..32767] из 16-битных слов, как в Hack:
  RAM[0..4]      SP, LCL, ARG, THIS, THAT
  RAM[5..12]     temp 0..7
  RAM[13..15]    R13, R14, R15 (служебные, их использует return)
  RAM[16..255]   static
  RAM[256..2047] стек
  RAM[2048..]    куча
  RAM[16384..]   экран, RAM[24576] клавиатура

Запуск:  python vm_playground.py
"""
import tkinter as tk
from tkinter import ttk

RAM_SIZE = 32768
SP, LCL, ARG, THIS, THAT = 0, 1, 2, 3, 4
SEG_BASE = {"local": LCL, "argument": ARG, "this": THIS, "that": THAT}
SCREEN, KBD = 16384, 24576


class VMError(Exception):
    pass


def s16(x):
    """Привести число к знаковому 16-битному (дополнительный код)."""
    x &= 0xFFFF
    return x - 65536 if x & 0x8000 else x


def num(s):
    """Число: 10, -5, 0x1F, 0b101."""
    try:
        return int(s, 0)
    except ValueError:
        try:
            return int(s, 10)
        except ValueError:
            raise VMError(f"не число: {s}")


# ----------------------------------------------------------------- VM ------
class VM:
    def __init__(self):
        self.prog, self.labels, self.funcs = [], {}, {}
        self.reset_memory()

    def reset_memory(self):
        self.ram = [0] * RAM_SIZE
        self.ram[SP] = 256
        # значения, которые курс ставит в тестовых .tst-файлах
        self.ram[LCL], self.ram[ARG] = 300, 400
        self.ram[THIS], self.ram[THAT] = 3000, 3010
        self.pc = 0
        self.changed = set()

    # --- доступ к памяти с проверкой границ
    def rd(self, a):
        if not 0 <= a < RAM_SIZE:
            raise VMError(f"адрес {a} вне RAM (0..{RAM_SIZE - 1})")
        return self.ram[a]

    def wr(self, a, v):
        if not 0 <= a < RAM_SIZE:
            raise VMError(f"адрес {a} вне RAM (0..{RAM_SIZE - 1})")
        self.ram[a] = s16(v)
        self.changed.add(a)

    # --- стек
    def push(self, v):
        sp = self.rd(SP)
        self.wr(sp, v)          # *SP = v
        self.wr(SP, sp + 1)     # SP++

    def pop(self):
        sp = self.rd(SP)
        if sp <= 256:
            raise VMError("стек пуст (SP = 256)")
        self.wr(SP, sp - 1)     # SP--
        return self.rd(sp - 1)  # return *SP

    # --- адрес в сегменте
    def addr(self, seg, i):
        if i < 0:
            raise VMError("индекс не может быть отрицательным")
        if seg in SEG_BASE:
            return self.rd(SEG_BASE[seg]) + i   # base + i
        if seg == "pointer":
            if i not in (0, 1):
                raise VMError("pointer: индекс 0 (THIS) или 1 (THAT)")
            return 3 + i
        if seg == "temp":
            if i > 7:
                raise VMError("temp: индекс 0..7")
            return 5 + i
        if seg == "static":
            if i > 239:
                raise VMError("static: индекс 0..239")
            return 16 + i
        raise VMError(f"неизвестный сегмент: {seg}")

    # --- загрузка программы
    def load(self, text):
        self.reset_memory()
        self.prog, self.labels, self.funcs = [], {}, {}
        scope = ""
        for n, raw in enumerate(text.splitlines()):
            line = raw.split("//")[0].strip()
            if not line:
                continue
            t = line.split()
            t[0] = t[0].lower()
            if t[0] == "function":
                if len(t) != 3:
                    raise VMError(f"строка {n + 1}: function имя k")
                scope = t[1]
                self.funcs[scope] = len(self.prog)
            elif t[0] == "label":
                if len(t) != 2:
                    raise VMError(f"строка {n + 1}: label имя")
                self.labels[f"{scope}${t[1]}"] = len(self.prog)
            self.prog.append((n, t, scope))
        # бутстрап как в курсе: SP=256, call Sys.init
        if "Sys.init" in self.funcs:
            self.pc = self.call("Sys.init", 0, len(self.prog))
            self.changed = set()

    def finished(self):
        return self.pc >= len(self.prog)

    # --- call / return
    def call(self, name, n, ret):
        if name not in self.funcs:
            raise VMError(f"функция {name} не найдена в программе")
        self.push(ret)                      # адрес возврата (номер команды)
        for p in (LCL, ARG, THIS, THAT):    # сохраняем кадр вызывающего
            self.push(self.rd(p))
        self.wr(ARG, self.rd(SP) - n - 5)   # ARG = SP - n - 5
        self.wr(LCL, self.rd(SP))           # LCL = SP
        return self.funcs[name]

    def do_return(self):
        frame = self.rd(LCL)
        self.wr(13, frame)                  # R13 = frame
        ret = self.rd(frame - 5)
        self.wr(14, ret)                    # R14 = адрес возврата
        self.wr(self.rd(ARG), self.pop())   # *ARG = pop()  (результат)
        self.wr(SP, self.rd(ARG) + 1)       # SP = ARG + 1
        for k, p in enumerate((THAT, THIS, ARG, LCL), 1):
            self.wr(p, self.rd(frame - k))  # восстанавливаем кадр
        if not 0 <= ret <= len(self.prog):
            raise VMError(f"return: плохой адрес возврата {ret}")
        return ret

    def target(self, scope, name):
        key = f"{scope}${name}"
        if key not in self.labels:
            raise VMError(f"метка {name} не найдена (область: '{scope}')")
        return self.labels[key]

    # --- выполнение одной команды; возвращает новый pc или None
    def exec_cmd(self, t, scope, next_pc):
        c, a = t[0], t[1:]

        def need(n):
            if len(a) != n:
                raise VMError(f"{c}: нужно аргументов: {n}")

        if c == "push":
            need(2)
            i = num(a[1])
            if a[0] == "constant":
                self.push(i)
            else:
                self.push(self.rd(self.addr(a[0], i)))
        elif c == "pop":
            need(2)
            if a[0] == "constant":
                raise VMError("pop constant невозможен")
            ad = self.addr(a[0], num(a[1]))
            self.wr(ad, self.pop())
        elif c in ("add", "sub", "and", "or", "eq", "gt", "lt"):
            need(0)
            y = self.pop()
            x = self.pop()
            r = {"add": x + y, "sub": x - y, "and": x & y, "or": x | y,
                 "eq": -1 if x == y else 0,
                 "gt": -1 if x > y else 0,
                 "lt": -1 if x < y else 0}[c]
            self.push(r)
        elif c in ("neg", "not"):
            need(0)
            x = self.pop()
            self.push(-x if c == "neg" else ~x)
        elif c == "label":
            need(1)
        elif c == "goto":
            need(1)
            return self.target(scope, a[0])
        elif c == "if-goto":
            need(1)
            if self.pop() != 0:
                return self.target(scope, a[0])
        elif c == "function":
            need(2)
            for _ in range(num(a[1])):
                self.push(0)            # k локальных переменных = 0
        elif c == "call":
            need(2)
            return self.call(a[0], num(a[1]), next_pc)
        elif c == "return":
            need(0)
            return self.do_return()
        else:
            raise VMError(f"неизвестная команда: {c}")
        return None

    def step(self):
        if self.finished():
            return False
        self.changed = set()
        _, t, scope = self.prog[self.pc]
        new = self.exec_cmd(t, scope, self.pc + 1)
        self.pc = self.pc + 1 if new is None else new
        return True

    def run_text(self, text):
        """Выполнить команды из строки ввода (через ';') поверх текущей памяти."""
        self.changed = set()
        for part in text.split(";"):
            part = part.split("//")[0].strip()
            if not part:
                continue
            t = part.split()
            t[0] = t[0].lower()
            scope = self.prog[self.pc][2] if self.pc < len(self.prog) else ""
            new = self.exec_cmd(t, scope, self.pc)
            if new is not None:
                self.pc = new


# ------------------------------------------------------------ примеры ------
SAMPLES = {
    "1. Арифметика на стеке": """\
push constant 7        // стек: 7
push constant 8        // стек: 7 8
add                    // 7 + 8 -> стек: 15
push constant 15       // стек: 15 15
eq                     // 15 == 15 -> true = -1 (все биты 1)
push constant 5        // стек: -1 5
neg                    // -5
add                    // -1 + (-5) = -6
not                    // побитовое НЕ: ~(-6) = 5
""",
    "2. Сегменты (local/argument/this/that/temp)": """\
push constant 10       // кладём 10
pop local 0            // RAM[LCL+0] = 10
push constant 21       // кладём 21
push constant 22       // кладём 22
pop argument 2         // RAM[ARG+2] = 22 (вершина стека)
pop argument 1         // RAM[ARG+1] = 21
push constant 36       // кладём 36
pop this 6             // RAM[THIS+6] = 36
push constant 42       // кладём 42
push constant 45       // кладём 45
pop that 5             // RAM[THAT+5] = 45
pop that 2             // RAM[THAT+2] = 42
push constant 510      // кладём 510
pop temp 6             // RAM[5+6] = 510
push local 0           // читаем 10
push that 5            // читаем 45
add                    // 10 + 45 = 55
push argument 1        // читаем 21
sub                    // 55 - 21 = 34
push this 6            // читаем 36
push this 6            // ещё раз 36
add                    // 72
sub                    // 34 - 72 = -38
push temp 6            // читаем 510
add                    // -38 + 510 = 472
""",
    "3. Вызов функции (call / return)": """\
function Main.add 0    // у функции 0 локальных переменных
push argument 0        // 1-й аргумент
push argument 1        // 2-й аргумент
add                    // складываем
return                 // результат -> RAM[ARG], кадр снимается

function Sys.init 0    // точка входа: бутстрап вызывает её сам
push constant 3        // 1-й аргумент для Main.add
push constant 4        // 2-й аргумент для Main.add
call Main.add 2        // в стек кладётся кадр: ret, LCL, ARG, THIS, THAT
push constant 10       // ещё одно значение
add                    // 7 + 10 = 17
return                 // выход из Sys.init -> программа завершена
""",
    "4. Цикл (сумма 5+4+3+2+1)": """\
function Sys.init 2    // local 0 = i, local 1 = sum (оба 0)
push constant 5        // кладём 5
pop local 0            // i = 5
label LOOP             // начало цикла
push local 1           // sum
push local 0           // i
add                    // sum + i
pop local 1            // sum = sum + i
push local 0           // i
push constant 1        // 1
sub                    // i - 1
pop local 0            // i = i - 1
push local 0           // кладём i для проверки
if-goto LOOP           // если i != 0 — на следующий круг
push local 1           // результат (15)
return                 // выход из Sys.init
""",
}


# ---------------------------------------------------------------- GUI ------
def fix_tree_tags(style):
    """Обход бага tk 8.6.9: цвета тегов Treeview не работают."""
    def fm(opt):
        return [e for e in style.map("Treeview", query_opt=opt)
                if e[:2] != ("!disabled", "!selected")]
    style.map("Treeview", foreground=fm("foreground"), background=fm("background"))


REGIONS = {
    "R0–R15 (SP, LCL, ARG, THIS, THAT, temp)": 0,
    "Static 16–255": 16,
    "Стек 256–2047": 256,
    "Куча 2048+": 2048,
    "Экран 16384+": SCREEN,
    "Клавиатура 24576": KBD,
}
RAM_ROWS = 48


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("nand2tetris VM — песочница")
        self.geometry("1500x860")
        fix_tree_tags(ttk.Style())
        self.vm = VM()
        self.start = 0
        self.running = False
        self.mono = ("Consolas", 11)
        self.build()
        self.on_sample()

    # ---------- построение окна
    def build(self):
        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=4, pady=4)
        left, mid, right = ttk.Frame(pw), ttk.Frame(pw), ttk.Frame(pw)
        pw.add(left, weight=3)
        pw.add(mid, weight=3)
        pw.add(right, weight=4)

        # --- левая колонка: программа, кнопки, ввод команд, лог
        top = ttk.Frame(left)
        top.pack(fill="x")
        self.sample = ttk.Combobox(top, values=list(SAMPLES), state="readonly")
        self.sample.current(0)
        self.sample.pack(side="left", fill="x", expand=True)
        self.sample.bind("<<ComboboxSelected>>", lambda e: self.on_sample())

        self.prog_text = tk.Text(left, height=22, width=52, font=self.mono, undo=True)
        self.prog_text.pack(fill="both", expand=True, pady=4)
        self.prog_text.tag_config("cur", background="#fff3a0")

        bar = ttk.Frame(left)
        bar.pack(fill="x")
        ttk.Button(bar, text="Загрузить / Сброс", command=self.load_program).pack(side="left")
        ttk.Button(bar, text="Шаг", command=self.do_step).pack(side="left", padx=4)
        self.run_btn = ttk.Button(bar, text="Запуск", command=self.toggle_run)
        self.run_btn.pack(side="left")
        ttk.Label(bar, text="  задержка, мс:").pack(side="left")
        self.speed = tk.Scale(bar, from_=20, to=1000, orient="horizontal", length=120)
        self.speed.set(250)
        self.speed.pack(side="left")

        ttk.Label(left, text="Команда напрямую (можно несколько через ;)").pack(anchor="w", pady=(8, 0))
        cmd = ttk.Frame(left)
        cmd.pack(fill="x")
        self.cmd_entry = ttk.Entry(cmd, font=self.mono)
        self.cmd_entry.pack(side="left", fill="x", expand=True)
        self.cmd_entry.bind("<Return>", lambda e: self.do_cmd())
        ttk.Button(cmd, text="Выполнить", command=self.do_cmd).pack(side="left", padx=4)
        self.cmd_entry.insert(0, "push constant 7; push constant 8; add")

        self.log_text = tk.Text(left, height=9, font=("Consolas", 10), state="disabled")
        self.log_text.pack(fill="both", expand=True, pady=4)

        # --- средняя колонка: указатели + вкладки стек/сегменты
        self.ptr_label = ttk.Label(mid, font=("Consolas", 12, "bold"), justify="left")
        self.ptr_label.pack(anchor="w", pady=2)
        nb = ttk.Notebook(mid)
        nb.pack(fill="both", expand=True)

        f_stack = ttk.Frame(nb)
        nb.add(f_stack, text="Стек (вершина внизу)")
        self.stack_tree = self.make_tree(f_stack, ("addr", "dec", "hex", "note"),
                                         (60, 70, 60, 200), 30)

        f_seg = ttk.Frame(nb)
        nb.add(f_seg, text="Сегменты")
        self.seg_tree = self.make_tree(f_seg, ("seg", "i", "addr", "val"),
                                       (90, 40, 70, 80), 30)

        # --- правая колонка: таблица RAM
        ctl = ttk.Frame(right)
        ctl.pack(fill="x")
        self.region = ttk.Combobox(ctl, values=list(REGIONS), state="readonly", width=38)
        self.region.current(0)
        self.region.pack(side="left")
        self.region.bind("<<ComboboxSelected>>", self.on_region)
        ttk.Label(ctl, text=" адрес:").pack(side="left")
        self.goto = ttk.Entry(ctl, width=8)
        self.goto.pack(side="left")
        self.goto.bind("<Return>", self.on_goto)
        ttk.Button(ctl, text="◀", width=3, command=lambda: self.scroll(-RAM_ROWS)).pack(side="left", padx=2)
        ttk.Button(ctl, text="▶", width=3, command=lambda: self.scroll(RAM_ROWS)).pack(side="left")
        self.follow = tk.BooleanVar(value=False)
        ttk.Checkbutton(ctl, text="следить за SP", variable=self.follow,
                        command=self.refresh).pack(side="left", padx=6)

        self.ram_tree = self.make_tree(right, ("addr", "dec", "hex", "bin", "note"),
                                       (60, 70, 60, 150, 220), RAM_ROWS)
        self.ram_tree.bind("<Double-1>", self.on_ram_click)

        ed = ttk.Frame(right)
        ed.pack(fill="x", pady=4)
        ttk.Label(ed, text="RAM[").pack(side="left")
        self.ed_addr = ttk.Entry(ed, width=8)
        self.ed_addr.pack(side="left")
        ttk.Label(ed, text="] =").pack(side="left")
        self.ed_val = ttk.Entry(ed, width=10)
        self.ed_val.pack(side="left", padx=2)
        self.ed_val.bind("<Return>", lambda e: self.write_ram())
        ttk.Button(ed, text="Записать", command=self.write_ram).pack(side="left", padx=4)
        ttk.Label(ed, text="(10, -5, 0x1F, 0b101; двойной клик по строке — взять адрес)").pack(side="left")

        self.status = ttk.Label(self, text="", foreground="#b00020")
        self.status.pack(fill="x", padx=6, pady=2)

        for tr in (self.stack_tree, self.ram_tree):
            tr.tag_configure("changed", background="#ffe08a")
            tr.tag_configure("sp", background="#cfe8ff")
            tr.tag_configure("free", foreground="#999999")
        self.seg_tree.tag_configure("changed", background="#ffe08a")

    def make_tree(self, parent, cols, widths, height):
        tr = ttk.Treeview(parent, columns=cols, show="headings", height=height)
        names = {"addr": "адрес", "dec": "dec", "hex": "hex", "bin": "bin",
                 "note": "что это", "seg": "сегмент", "i": "i", "val": "значение"}
        for c, w in zip(cols, widths):
            tr.heading(c, text=names.get(c, c))
            tr.column(c, width=w, anchor="w")
        tr.pack(fill="both", expand=True)
        return tr

    # ---------- действия
    def set_status(self, msg=""):
        self.status.config(text=msg)

    def log(self, msg):
        self.log_text.config(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def on_sample(self):
        self.prog_text.delete("1.0", "end")
        self.prog_text.insert("1.0", SAMPLES[self.sample.get()])
        self.load_program()

    def load_program(self):
        self.running = False
        self.run_btn.config(text="Запуск")
        self.set_status()
        try:
            self.vm.load(self.prog_text.get("1.0", "end"))
            self.log("--- программа загружена, память сброшена ---")
        except VMError as e:
            self.set_status(str(e))
        self.refresh()

    def do_step(self):
        vm = self.vm
        if vm.finished():
            self.set_status("Программа завершена. Нажми «Загрузить / Сброс».")
            self.running = False
            self.run_btn.config(text="Запуск")
            return False
        ln, t, _ = vm.prog[vm.pc]
        try:
            vm.step()
            self.set_status()
            self.log(f"{ln + 1:>3}: {' '.join(t):<24} SP={vm.ram[SP]}")
        except VMError as e:
            self.set_status(f"Ошибка в строке {ln + 1}: {e}")
            self.running = False
            self.run_btn.config(text="Запуск")
            self.refresh()
            return False
        self.refresh()
        return True

    def toggle_run(self):
        if self.running:
            self.running = False
            self.run_btn.config(text="Запуск")
            return
        self.running = True
        self.run_btn.config(text="Стоп")
        self.tick()

    def tick(self):
        if not self.running:
            return
        if not self.do_step():
            return
        if self.vm.finished():
            self.running = False
            self.run_btn.config(text="Запуск")
            self.set_status("Программа завершена.")
            return
        self.after(int(self.speed.get()), self.tick)

    def do_cmd(self):
        text = self.cmd_entry.get()
        try:
            self.vm.run_text(text)
            self.set_status()
            self.log(f"> {text}   SP={self.vm.ram[SP]}")
        except VMError as e:
            self.set_status(str(e))
        self.refresh()

    def write_ram(self):
        try:
            a, v = num(self.ed_addr.get()), num(self.ed_val.get())
            self.vm.changed = set()
            self.vm.wr(a, v)
            self.set_status()
            self.log(f"RAM[{a}] = {s16(v)}")
        except VMError as e:
            self.set_status(str(e))
        self.refresh()

    def on_ram_click(self, _e):
        sel = self.ram_tree.selection()
        if sel:
            a = self.ram_tree.item(sel[0], "values")[0]
            self.ed_addr.delete(0, "end")
            self.ed_addr.insert(0, a)
            self.ed_val.focus()

    def on_region(self, _e=None):
        self.start = REGIONS[self.region.get()]
        self.follow.set(False)
        self.refresh()

    def on_goto(self, _e=None):
        try:
            self.start = max(0, min(RAM_SIZE - 1, num(self.goto.get())))
            self.follow.set(False)
            self.set_status()
        except VMError as e:
            self.set_status(str(e))
        self.refresh()

    def scroll(self, d):
        self.start = max(0, min(RAM_SIZE - RAM_ROWS, self.start + d))
        self.follow.set(False)
        self.refresh()

    # ---------- отрисовка
    def notes(self, a):
        r = self.vm.ram
        n = []
        names = {0: "SP", 1: "LCL", 2: "ARG", 3: "THIS", 4: "THAT",
                 13: "R13 (frame)", 14: "R14 (ret)", 15: "R15"}
        if a in names:
            n.append(names[a])
        elif 5 <= a <= 12:
            n.append(f"temp {a - 5}")
        elif 16 <= a < 256:
            n.append(f"static {a - 16}")
        elif a == SCREEN:
            n.append("SCREEN")
        elif a == KBD:
            n.append("KBD")
        for nm, p in (("LCL", LCL), ("ARG", ARG), ("THIS", THIS), ("THAT", THAT)):
            if a == r[p]:
                n.append(f"← {nm}[0]")
        if a == r[SP]:
            n.append("← SP")
        if a == r[SP] - 1 and a >= 256:
            n.append("вершина")
        return "  ".join(n)

    @staticmethod
    def fmt(v):
        u = v & 0xFFFF
        b = format(u, "016b")
        return str(v), f"{u:04X}", " ".join(b[i:i + 4] for i in range(0, 16, 4))

    def refresh(self):
        vm, r = self.vm, self.vm.ram
        self.ptr_label.config(
            text=f"SP={r[SP]}   LCL={r[LCL]}   ARG={r[ARG]}\n"
                 f"THIS={r[THIS]}   THAT={r[THAT]}   PC={vm.pc}/{len(vm.prog)}")

        # подсветка текущей строки программы
        self.prog_text.tag_remove("cur", "1.0", "end")
        if not vm.finished():
            ln = vm.prog[vm.pc][0] + 1
            self.prog_text.tag_add("cur", f"{ln}.0", f"{ln}.end+1c")
            self.prog_text.see(f"{ln}.0")

        # стек: дно (256) сверху, вершина внизу — стек растёт вниз по таблице
        self.stack_tree.delete(*self.stack_tree.get_children())
        last = None
        for a in range(max(256, r[SP] - 400), r[SP]):
            d, h, _ = self.fmt(r[a])
            last = self.stack_tree.insert("", "end", values=(a, d, h, self.notes(a)),
                                          tags=("changed",) if a in vm.changed else ())
        if last:
            self.stack_tree.see(last)   # всегда показывать вершину

        # сегменты
        self.seg_tree.delete(*self.seg_tree.get_children())
        rows = []
        for seg, p in SEG_BASE.items():
            rows += [(seg, i, r[p] + i) for i in range(8)]
        rows += [("pointer", i, 3 + i) for i in range(2)]
        rows += [("temp", i, 5 + i) for i in range(8)]
        rows += [("static", i, 16 + i) for i in range(8)]
        for seg, i, a in rows:
            if 0 <= a < RAM_SIZE:
                self.seg_tree.insert("", "end", values=(seg, i, a, r[a]),
                                     tags=("changed",) if a in vm.changed else ())

        # таблица RAM
        if self.follow.get():
            self.start = max(0, min(RAM_SIZE - RAM_ROWS, r[SP] - RAM_ROWS // 2))
        self.ram_tree.delete(*self.ram_tree.get_children())
        for a in range(self.start, min(RAM_SIZE, self.start + RAM_ROWS)):
            d, h, b = self.fmt(r[a])
            tags = []
            if 256 <= a < 2048 and a >= r[SP]:
                tags.append("free")
            if a == r[SP]:
                tags.append("sp")
            if a in vm.changed:
                tags.append("changed")
            self.ram_tree.insert("", "end", values=(a, d, h, b, self.notes(a)), tags=tags)


if __name__ == "__main__":
    App().mainloop()