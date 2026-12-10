show_case = '''
/**
 * Класс, в котором есть все конструкции языка Jack.
 * Это многострочный комментарий документации.
 */
class Showcase {

    // ----- переменные класса -----
    static int count, limit;        // static: общие для всего класса, имена через запятую
    static boolean ready;

    field int x, y;                 // field: свои у каждого объекта
    field char letter;
    field Array data;
    field String name;
    field Showcase next;            // поле, тип которого это класс

    /* ----- конструктор ----- */
    constructor Showcase new(int ax, int ay) {
        let x = ax;
        let y = ay;
        let letter = 65;            // char хранится как число (65 это 'A')
        let data = Array.new(3);    // вызов конструктора другого класса
        let name = "Jack";          // строковая константа
        let next = null;            // null
        let limit = 100;
        let count = count + 1;
        let ready = true;           // true
        return this;                // конструктор возвращает объект
    }

    // ----- метод void: освобождение памяти -----
    method void dispose() {
        do data.dispose();          // do: вызов метода объекта, результат не нужен
        do Memory.deAlloc(this);    // do: вызов функции, this как аргумент
        return;                     // return без значения
    }

    // ----- простые методы -----
    method int getX() {
        return x;
    }

    method char getLetter() {
        return letter;
    }

    method Showcase self() {
        return this;                // this как значение
    }

    method void move(int dx, int dy) {
        let x = x + dx;
        let y = y + dy;
        return;
    }

    // ----- все операции и унарные -----
    method int arithmetic(int a, int b) {
        var int sum, diff, prod, quot;      // var: несколько имён
        var boolean flag;

        let sum = a + b;
        let diff = a - b;
        let prod = a * b;
        let quot = a / b;
        let flag = (a < b) | (a > b) | (a = b);     // сравнения, | и скобки
        let flag = flag & ~(a = b);                 // & и унарное ~
        return -(sum + diff) + (prod - quot);       // унарный минус
    }

    // ----- if / else -----
    function int classify(int n) {
        if (n < 0) {
            return -1;
        } else {
            if (n = 0) {
                return 0;
            }
        }
        return 1;
    }

    // ----- while -----
    function int sumTo(int n) {
        var int i, total;
        let i = 1;
        let total = 0;
        while (~(i > n)) {
            let total = total + i;
            let i = i + 1;
        }
        return total;
    }

    // ----- массивы -----
    method int arrays() {
        var int i;
        let i = 0;
        while (i < 3) {
            let data[i] = i * 10;           // запись в элемент массива
            let i = i + 1;
        }
        let data[data[0] + 1] = 7;          // индекс сам читает массив
        return data[0] + data[1] + data[2]; // чтение элементов
    }

    // ----- строки и вывод -----
    method void print() {
        do Output.printString(name);
        do Output.printString(": ");
        do Output.printInt(x);
        do Output.println();
        return;
    }

    // ----- все виды вызовов -----
    method int calls() {
        var Showcase other;
        let other = Showcase.new(1, 2);     // вызов конструктора
        do move(1, 1);                      // свой метод (без имени объекта)
        do other.move(10, 10);              // метод другого объекта
        let next = other;
        if (next = null) {                  // сравнение с null
            return 0;
        }
        return Showcase.classify(x) + other.getX() + Showcase.getCount();   // функции
    }

    // ----- функции (без объекта) -----
    function int getCount() {
        return count;
    }

    function boolean isReady() {
        return ready;
    }
}


'''