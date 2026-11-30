# midoriframe DSL v0.1 语言规范

本文规定 `.mdr` 指令定义的语法、语义与流水线时序。安装和仿真命令见 [README](README.md)。

## 1. 写第一条指令

一个 `.mdr` 文件描述一套指令， 每一条指令的代码是下面这个样子：

```mdr
add {
	// 这是行注释
    match(ins[31:26] == 6'd0 && ins[5:0] == 6'h20);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    rd: 5 = ins[15:11];
    D { update 32'd1 << rd; } // D 级确定写入目标为 rd
    E { yield grf_read(rs) + grf_read(rt); } // E 级产生要写入的值是 GPR[rs] + GPR[rt]
    /*
    	这是跨行注释
    */
}
```

每个指令定义包含唯一的助记符（`add`）和一个 `match`，`match(条件)` 表示指令编码被解释为当前指令的条件。

`D{...}` 和 `E{...}` 表示这条指令在 D, E 级的执行逻辑。M 级 `add` 什么都不做，因此 `M{...}` 可以省略，F 级和 W 级由编译器生成，代码中不需要出现。

`update 32'd1 << rd` 是用来指定这条指令写入的寄存器目标，`yield 表达式` 用来指定写入目标寄存器的值。这两个部分的细节会在后面详细介绍。

`ins` 是当前指令的 32 位机器码。`match` 只允许引用机器码 `ins` 和编译期常量，表达式宽度必须是 1 位。字段别名若在 `match` 中使用，须先声明，例如像下面这样：

```mdr
add {
	opcode: 6 = ins[31-:6];
	funct: 6 = ins[0+:6];
    match(opcode == 6'd0 && funct == 6'h20);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    rd: 5 = ins[15:11];
    D { update 32'd1 << rd; }
    E { yield grf_read(rs) + grf_read(rt); }
}
```

`ins` 与 `pc` 在各指令内部始终表示同一条指令。`pc` 是该指令的字节地址，供 D、E、M 读取。D、E、M 块可省略，每级最多出现一次，出现时按 D、E、M 排列，且必须有大括号。F 负责取指，W 负责提交 GPR 写回，两级由生成器提供。

## 2. 数据、位宽和作用域

### 声明与赋值

声明一个定位宽向量：`name: width;` 

声明的同时可以初始化：`name: width = expr;`

向量的二进制位下标为 `0` 到 `width - 1`，相当于 verilog 中的 `reg [width - 1:0] name;`

位宽必须是编译期正整数，没有初始值的变量需要先赋值再读；在条件赋值中，应保证所有能到达该读取的路径都已经定义它。只有部分位已定义时，只能读取已知定义的位或位段。

普通的赋值语义和 verilog 阻塞赋值类似，例如：

```mdr
...
D {
	tmp: 5 = rs;
	rs = rt;
	rt = tmp;
}
```

这样会交换 `rs` 和 `rt` 两个向量。

每个向量有自己的作用域，和 C 语言类似。例如上面的例子中，`tmp` 的作用域只在 D 级中，在 D 级大括号外无法访问。

指令外层声明可以出现在级块之间，并从声明处向后可见。打算跨级传递的值应在指令外层声明。外层带初值的声明是只读译码别名，初值只能依赖 `ins` 和常量；需要在流水级内修改的变量应在外层只声明位宽。块内变量只在所属块及其子块可见。省略大括号的控制流主体仍有自己的作用域。

```mdr
beq {
    match((ins & 32'hfc000000) == 32'h10000000);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    imm: 16 = ins[15:0];

    D {
        if (grf_read(rs) == grf_read(rt)) {
        	off: 32 = {{14{imm[15]}}, imm, 2'b00};
            jump(pc + 32'd4 + off);
        }
    }
}
```

例如 `off` 的作用域就只在 `if` 中，在 `if` 外无法访问，这里和 C 语言是一样的。

### 字面量与符号性

支持十进制整数，以及 Verilog 的二进制、八进制、十进制、十六进制定宽字面量，如 `5'd31`、`16'hff00`、`6'b11_0111`。下划线用于分组。`32'sd4` 是带符号字面量。

带进制标记的字面量也可省略宽度，如 `'hff`。Verilog 未知位可用 `x` 或 `z` 表示，须编译期求出确定整数的地方不能使用未知位。

变量默认无符号。`signed(expr)` 保持位宽并把表达式解释为有符号值。两边都应按有符号比较时，可写 `signed(a) < signed(b)`。赋值、比较和运算按 Verilog 的位宽及符号上下文处理，窄目标会截断。

可以通过显式拼接避免混合符号表达式中的扩展歧义，例如 `{{16{imm[15]}}, imm}` 把 16 位立即数按符号扩展到 32 位。

### 运算、选择和拼接

这里涵盖了 verilog 支持的大部分运算方式。

| 类别 | 写法 |
|---|---|
| 算术 | `+ - * / % **`，以及一元 `+ -` |
| 按位 | `~ & \| ^ ~^ ^~` |
| 一元归约 | `& ~& \| ~\| ^ ~^ ^~` |
| 逻辑 | `! && \|\|` |
| 比较 | `< <= > >= == != === !==` |
| 移位 | `<< >> <<< >>>` |
| 条件表达式 | `condition ? a : b` |
| 位选与位段 | `x[i]`、`x[31:16]`、`x[i +: 8]`、`x[i -: 8]` |
| 拼接与重复 | `{a, b}`、`{4{byte}}` |
| 符号转换 | `signed(expr)` |

从高到低的主要优先级是选择和一元运算、乘方、乘除余、加减、移位、关系、相等、按位 AND/XOR/OR、逻辑 AND/OR、三目。用圆括号显式标明需要的分组。常规位段的两个端点须是编译期常量且高位在前。`+:` 和 `-:` 的起点可变但宽度必须已知。重复次数须是编译期正整数。

## 3. 条件和静态循环

`if (cond) statement` 可带 `else statement`，两个分支各自可写一条语句或用大括号写多条。`else if` 是 `else` 后接一个 `if`，嵌套时 `else` 匹配最近一个未匹配的 `if`。

```text
if (flag)
    value = a;
else
    value = b;

for (i = 31; i >= 0; i = i - 1) // i 是循环索引，无需声明
    count = count + word[i];
```

`for` 的条件只能是后面的四种： `i < limit`、`i <= limit`、`i > limit` 、`i >= limit`

更新只可以使用 `i = i + step` 或 `i = i - step`两种方式。

这是为了保证循环的初值、边界和正步长都在编译期求出，索引是循环体内只读的有符号 32 位值。

循环可以正向、倒向和跳步，也可嵌套。内层边界可引用外层已展开的索引。

例如 `for (i = 7; i >= 0; i = i - 2)` 访问 `7、5、3、1`。条件开始即为假时不展开主体。编译器会拒绝零步长、越界以及使成立条件远离终点的更新。一条指令的展开次数上限为 65,536。

## 4. 流水线原语

| 原语 | 可用阶段 | 语义 |
|---|---|---|
| `grf_read(r)` | D/E/M | 返回指定 GPR 的旧值，按使用级等待或转发；`$0` 恒为零 |
| `dm_read(addr, size)` | M | 按字节地址读取 `size` 字节，返回相应宽度的无符号值；`size` 必须为常量 1、2 或 4 |
| `dm_write(addr, val);` | M | 写一个 32 位整字；忽略地址低两位 |
| `dm_write(addr, size, val);` | M | P6 写入 `size` 字节，`size` 须为常量 1 或 2 |
| `mdu_write_hi(val, lag);`、`mdu_write_lo(val, lag);` | E | P6 提交 HI/LO 写入 |
| `mdu_read_hi()`、`mdu_read_lo()` | E/M | P6 读取 HI/LO，返回 32 位无符号值 |
| `jump(addr);` | D/E/M | 为本条指令指定跳转目标 `addr` |
| `annul_delay_slot();` | D/E/M | 取消本条指令的延迟槽 |
| `update bitmap;`、`yield value;` | D/E/M | 更新当前指令的写回承诺 |

GPR 编号为 `0 ~ 31`，用五位整数指定。

每条执行路径最多一次 DM 访问。

DM 读写控制和地址不能依赖同一次 DM 读数。P5 内置 DM 为小端，字节由低两位选取、半字由 bit 1 选取、整字忽略低两位。需要符号扩展窄读取时，可用 `yield signed(data);`。

P6 的三参数写入按小端字节通道生成 `m_data_byteen` 和 `m_data_wdata`。字节写入使用地址低两位，半字写入使用 bit 1。P5 Verilog 后端只接受整字写入。`--p6-narrow-writes` 允许 P5 目标在 IR 与依赖分析中使用三参数写入。

### 4.1 多级跳转和延迟槽

跳转指令的延迟槽为该指令地址 `pc + 4` 处的指令。延迟槽默认执行，与是否跳转以及作出判定的流水级无关。在延迟槽中执行跳转指令的行为未定义。

一条动态指令可在 D、E、M 级执行 `jump(addr)`。延迟槽之后的取指地址由按 D、E、M 顺序首次执行的 `jump` 指定。若各级均未执行 `jump`，继续从该指令的 `pc + 8` 取指。首次执行 `jump` 后，该指令仍执行后续流水级的操作。后续的 `jump` 对取指地址无影响。

在同一流水级的一条执行路径上，`jump` 应至多执行一次。编译器对可静态识别的重复跳转给出诊断。若该级的多个独立条件在运行时同时成立且未触发诊断，则采用按语句执行顺序最先执行的 `jump` 的目标。

### 4.2 取指时序

当指令所在级执行了 `jump`，或已能确定后续流水级均不会执行 `jump` 或 `annul_delay_slot()` 时，该级结束的上升沿更新取指 PC。该上升沿同时将延迟槽写入 IF/ID。若延迟槽已取消，则写入气泡。

等待后续级判定时，取指 PC 保持为延迟槽地址，每个上升沿向 IF/ID 写入气泡，跳转指令继续推进。若判定须在 D、E、M 级完成且无数据阻塞，则相对于顺序取指分别额外等待零、一、两拍。若 D 级存在数据阻塞，则保持取指 PC 和 IF/ID，在 ID/EX 插入气泡。跳转指令从 D 级发出后再按跳转时序推进。

`beq` 在 D 级判定跳转。写入 ID/EX 的上升沿同时更新取指 PC，并将延迟槽写入 IF/ID。以下 `beqe` 在 E 级判定跳转。

```mdr
beqe {
    match(ins[31:26] == 6'h3c);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    off: 16 = ins[15:0];
    extoffset: 32 = {{14{off[15]}}, off, 2'b00};

    E {
        if (grf_read(rs) == grf_read(rt))
            jump(pc + 32'd4 + extoffset);
    }
}
```

`beqe` 在 D 级时，下一上升沿将 `beqe` 写入 ID/EX，向 IF/ID 写入气泡，PC 保持为延迟槽地址。`beqe` 在 E 级决定是否跳转，下一上升沿将延迟槽写入 IF/ID，并按 E 级判定更新 PC。

`jm` 在 E 级计算地址，在 M 级根据 DM 和 GPR 的读数决定是否跳转。

```mdr
jm {
    match(ins[31:26] == 6'h3d);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    off: 16 = ins[15:0];
    extoff: 32 = {{16{off[15]}}, off};
    addr: 32;

    E {
        addr = grf_read(rs) + extoff;
    }
    M {
        target: 32 = dm_read(addr, 4);
        if (target == grf_read(rt))
            jump(target);
    }
}
```

`jm` 在 E 级尚不能判定是否跳转。写入 EX/MEM 的上升沿向 IF/ID 插入第二个气泡，PC 仍指向延迟槽。此时的流水线状态如下。

| 位置 | IM[pc] | IF/ID | ID/EX | EX/MEM |
|---|---|---|---|---|
| 指令 | `jm` 的延迟槽 | 气泡 | 气泡 | `jm` |

`jm` 在 M 级根据 DM 读数判定是否跳转。下一上升沿将延迟槽写入 IF/ID，同时更新 PC。

`bdem` 在 D、E、M 级分别指定跳转条件和目标。

```mdr
bdem {
    match(ins[31:26] == 6'h3e);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    rd: 5 = ins[15:11];

    D {
        if (grf_read(rs) != 0) jump(pc + 32'd20);
    }
    E {
        if (grf_read(rt) != 0) jump(pc + 32'd24);
    }
    M {
        if (grf_read(rd) != 0) jump(pc + 32'd28);
    }
}
```

`bdem` 根据各级的跳转结果决定是否继续等待。D 级条件成立时，在写入 ID/EX 的上升沿采用 `pc + 20`。D 级条件为假时，保持 PC 在延迟槽地址，等 E 级判定是否采用 `pc + 24`。若 D、E 级条件均为假，则继续等待 M 级。M 级条件成立时采用 `pc + 28`，否则从 `pc + 8` 继续取指。

### 4.3 清空延迟槽

若指令定义包含 `annul_delay_slot()`，则所有 `jump` 均须位于最晚出现 `annul_delay_slot()` 的流水级或其后。该约束适用于整个指令定义，包括互斥分支及不可达语句。违反该约束时，编译器须给出诊断。

一条动态指令只要执行一次 `annul_delay_slot()`，其延迟槽即取消。清槽不改变跳转目标。若未执行 `jump`，则跳过延迟槽，从该指令的 `pc + 8` 继续取指。

以下定义违反清槽的流水级约束。E 级包含清槽操作，因此 D 级的 `jump` 须诊断。若 M 级也包含清槽操作，则 D、E 级的 `jump` 均违反该约束。

```mdr
bdemclr {
    match(ins[31:26] == 6'h3f);
    D {
        if (ins[0]) jump(pc + 32'd20);
    }
    E {
        if (ins[1]) jump(pc + 32'd24);
        if (ins[2]) annul_delay_slot();
    }
}
```

以下定义在 D、E、M 级分别判断是否清槽，并仅在 M 级跳转。`ins[2:0]` 任一位为 1 时取消延迟槽。无论是否清槽，`GPR[rt]` 非零时跳转到 `pc + 28`，否则从 `pc + 8` 继续取指。

```mdr
bdemclr {
    match(ins[31:26] == 6'h3f);
    rt: 5 = ins[20:16];

    D {
        if (ins[0]) annul_delay_slot();
    }
    E {
        if (ins[1]) annul_delay_slot();
    }
    M {
        if (ins[2]) annul_delay_slot();
        if (grf_read(rt) != 0) jump(pc + 32'd28);
    }
}
```

`bemclr` 在 E 级决定是否清槽。E 级跳转成立时，在写入 EX/MEM 的上升沿更新 PC。E 级跳转未成立时，PC 仍指向延迟槽，等 M 级读取 DM 并判定是否跳转。无论在哪一级结束等待，E 级的清槽结果决定 IF/ID 写入延迟槽还是气泡。[练习题 bemclr](README.md#练习题示例)

### 4.4 P6 的 HI/LO 操作

MDU 原语仅在 `--buaa=p6` 下有效。每条指令定义至多包含一次 `mdu_write_hi` 和一次 `mdu_write_lo`，即使两个调用位于互斥分支也须满足该限制。循环展开后同一写入原语出现多次时，编译器须给出诊断。读取原语可出现在 E、M 级。

`mdu_write_hi(val, lag)` 和 `mdu_write_lo(val, lag)` 的写入值按 32 位赋值规则转换。`lag` 按其表达式位宽解释为无符号周期数，可以依赖 E 级已可用的数据。只有实际执行的写入参与启动和计数。在 E 级结束的上升沿，MDU 锁存各写入的值和 lag。lag 为零时在该上升沿完成写入，lag 非零时在其后的第 lag 个上升沿完成写入。

E 级中任一实际写入的 lag 非零时，`start` 在该 E 级周期有效。`buzy` 从启动采样的上升沿之后保持为 1，直到全部延迟写入完成。HI、LO 的 lag 可以不同，分别在各自的上升沿更新，忙状态持续至两者全部完成。所有实际写入的 lag 均为零时，`start` 和本次操作的忙状态均为零。复位清零 HI、LO，并取消尚未完成的写入。

```mdr
mult {
    match((ins & 32'hfc00003f) == 32'h00000018);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    E {
        res: 64 = signed(grf_read(rs)) * signed(grf_read(rt));
        mdu_write_lo(res[31:0], 5);
        mdu_write_hi(res[63:32], 5);
    }
}
```

MDU 的资源等待仅发生在 D 级。在 GPR 数据相关阻塞之外，可能执行任一 MDU 原语的指令须检查 `start | buzy`。该值为 1 时保持 PC 和 IF/ID，在 ID/EX 插入气泡，E、M、W 级继续推进。

MDU 原语的执行条件可以依赖指令编码、PC 和 GPR 数据。条件仅依赖指令编码及 PC 时，在 D 级精确判定。条件依赖 `RF[k]` 时，仅当本条指令原有的最早使用级为 D，即 `t_I(k)=0`，该值才可用于精确判定，并须满足 D 级数据就绪与转发要求。`t_I(k)>0` 的 GPR、DM 读数及 HI/LO 读数均视为 D 级未知量。条件包含未知量时，保守认为该原语可能执行。该分析不改变 GPR 的使用级。

例如，若 E 级中的条件使用在 D 级赋值的 `RD1`，则可用 D 级的 `RD1` 判断是否需要等待 MDU。若条件直接读取仅在 E 级使用的 GPR，则即使其运行期条件为假，D 级仍须等待已有 MDU 操作结束。分支未执行任何 MDU 写入时，不产生新的启动请求。

`mdu_read_hi()` 和 `mdu_read_lo()` 返回调用所在级的寄存器值。指令内对同一个 HI 或 LO 先执行写入原语、后执行读取原语的行为未定义，与延迟写入是否完成无关。编译器不检查这类访问顺序。程序可以先读后写，也可以根据互斥路径写入一个寄存器并读取另一个寄存器。

```mdr
hlswap {
    match(ins[31:26] == 6'h3f);
    E {
        lo: 32 = mdu_read_lo();
        hi: 32 = mdu_read_hi();
        mdu_write_hi(lo, 0);
        mdu_write_lo(hi, 0);
    }
}
```

## 5. Promise、阻塞和转发

每条指令最多写一个 GPR。`update` 的操作数按 32 位解释，每一位代表对应编号的寄存器。第一次 `update` 设定 bitmap，后续 `update` 与当前 bitmap 取交集。`yield` 单独提供 32 位写回值，可以出现在确定最终目标之前或之后，每条路径至多一次。W 只有在目标唯一且值已产生时才提交；无更新、空 bitmap 或仅选 `$0` 时没有架构写入。最终多位或选中非零寄存器却没有 `yield` 的行为未定义。

例如 `update 32'h0000_ffff;` 表示将来可能写低 16 个寄存器。若最后实际要写 `rt`，而 `rt` 可能大于 15，就须一开始用 `(32'd1 << rt) | 32'h0000_ffff` 把它纳入候选。被排除的位不能被后续更新重新加入。`update 32'd0;` 可以取消尚未确定的写回。

GPR 在 D 建立读请求，D、E、M 中 `grf_read` 的使用级分别对应 `Tuse=0、1、2`。例如，在 D 把 `grf_read(rt)` 读进局部量时，即使该量到 M 才传给存储，读取本身仍发生在 D；若希望使用 M 级旁路，应在 M 调用 `grf_read(rt)`。

D 检查 E、M、W 中离当前指令最近的候选写者。仅当它还需要的流水边界数超过 `Tuse` 才阻塞。若目标在后级才首次更新，后端会提前公布保守的 RAW 候选集合，避免消费者过早读取旧值。稳定的单一目标与写回数据都已具备时，下一拍可转发。实际路径已知时可使用该路径的完成边界；路径未定时保守等待。阻塞保持 PC 和 FD，在 DE 插入气泡，较老指令继续前进。

以基础 P5 指令为例，紧邻的 `lw → add` 在 E 消费 load 结果，会停一拍；`lw → beq` 在 D 消费，会停两拍；`lw → sw` 如果仅存储数据相关，则可以在 M 接收转发而无需停拍。[条件就绪示例](examples/conditional.mdr)展示同一条指令可能在 E→M 或 M→W 后才可转发。

## 6. 练习题与题面 RTL 对照

题目编号来自 *BUAA-CO_P3-P6-local_judge* 的《P5 往年题目册》和《P5 模拟题目册》。RTL 栏是对应题意的行为片段，`GRF` 表示指令执行前的寄存器值，`DM` 按字索引，`PC` 表示本条指令地址，`next_pc` 表示延迟槽后的控制流目标。片段用于说明题意，单独一段并不包含流水线和阻塞处理。下面每个 `mdr` 代码块都是一条完整定义，可单独保存，也可与 [基础指令集](examples/p5.mdr)放入同一个输入文件。

### P5-Q02 · bgezall

编码为 `110000 rs 00000 offset16`。总是将 `PC+8` 写入 `$31`。`rs` 为非负有符号数时保留延迟槽并跳转；否则清槽。

```verilog
GRF[31] <= PC + 32'd8;
if ($signed(GRF[rs]) >= 0)
    next_pc = PC + 32'd4 + {{14{offset[15]}}, offset, 2'b00};
else begin
    annul_slot = 1'b1;
    next_pc = PC + 32'd8;
end
```

```mdr
bgezall {
    match(ins[31:26] == 6'b110000 && ins[20:16] == 5'd0);
    rs: 5 = ins[25:21];
    off: 16 = ins[15:0];
    D {
        update 32'd1 << 5'd31;
        yield pc + 32'd8;
        if (signed(grf_read(rs)) >= 32'sd0)
            jump(pc + 32'd4 + {{14{off[15]}}, off, 2'b00});
        else
            annul_delay_slot();
    }
}
```

### P5-Q06 · lrm

编码为 `110011 base rt offset16`。读一个字，以最低五位为目的编号，把旧 `rt` 写到该寄存器。

```verilog
address = GRF[base] + {{16{offset[15]}}, offset};
word = DM[address[31:2]];
GRF[word[4:0]] <= GRF[rt];
```

```mdr
lrm {
    match(ins[31:26] == 6'b110011);
    base: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    off: 16 = ins[15:0];
    D { update 32'hffff_ffff; }
    addr: 32;
    E { addr = grf_read(base) + {{16{off[15]}}, off}; }
    M {
        word: 32 = dm_read(addr, 4);
        yield grf_read(rt);
        update 32'd1 << word[4:0];
    }
}
```

### P5-Q20 · ccc

编码为 `000000 rs rt rd 00000 110101`。比较 `rs` 的前导零数与 `rt` 的前导一数。前者严格更大时取 `rs` 的高半字与 `rt` 的低半字，否则交换来源。

```verilog
zeros = 0; ones = 0; stop_rs = 0; stop_rt = 0;
for (i = 31; i >= 0; i = i - 1) begin
    if (!stop_rs && !a[i]) zeros = zeros + 1;
    else stop_rs = 1;
    if (!stop_rt && b[i]) ones = ones + 1;
    else stop_rt = 1;
end
GRF[rd] <= zeros > ones ? {a[31:16], b[15:0]} : {b[31:16], a[15:0]};
```

这里 `a = GRF[rs]`，`b = GRF[rt]`。计数最大为 32，使用 6 位即可。

```mdr
ccc {
    match(ins[31-:6] == 6'd0 && ins[10:6] == 5'd0 && ins[0+:6] == 6'h35);
    rs: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    rd: 5 = ins[15:11];
    D { update 32'd1 << rd; }
    E {
        a: 32 = grf_read(rs);
        b: 32 = grf_read(rt);
        zeros: 6 = 0;
        ones: 6 = 0;
        stop_rs: 1 = 0;
        stop_rt: 1 = 0;
        for (i = 31; i >= 0; i = i - 1) {
            if (!stop_rs && !a[i]) zeros = zeros + 1;
            else stop_rs = 1;
            if (!stop_rt && b[i]) ones = ones + 1;
            else stop_rt = 1;
        }
        yield zeros > ones ? {a[31:16], b[15:0]} : {b[31:16], a[15:0]};
    }
}
```

### P5-M10 · lwxsel

编码为 `110111 base rt offset16`。偏移量以字为单位。把读出的字与旧 `rt` 异或。如果最高位为 1 就写 `rt`，否则用异或结果的低四位决定目的寄存器。两条路径都写原始读数。

```verilog
address = GRF[base] + {{14{offset[15]}}, offset, 2'b00};
word = DM[address[31:2]];
mixed = word ^ GRF[rt];
if (mixed[31]) GRF[rt] <= word;
else GRF[mixed[3:0]] <= word;
```

```mdr
lwxsel {
    match(ins[31-:6] == 6'b11_0111);
    base: 5 = ins[25:21];
    rt: 5 = ins[20:16];
    off: 16 = ins[15:0];
    D { update (32'd1 << rt) | 32'h0000_ffff; }

    addr: 32;
    E { addr = grf_read(base) + {{14{off[15]}}, off, 2'b00}; }
    M {
        word: 32 = dm_read(addr, 4);
        mixed: 32 = word ^ grf_read(rt);
        yield word;
        if (mixed[31]) update 32'd1 << rt;
        else update 32'd1 << mixed[3:0];
    }
}
```

## 7. 中间表示与实现约束

`--buaa=p6` 与 `--buaa=p5` 指定编译目标，默认目标为 P6。目标选择同样适用于 IR 和依赖分析输出。P5 目标中的 MDU 原语须诊断，包括不可达分支中的调用。

指令译码定义于生成的 `decode.vh` 中。`DCtrl`、`ECtrl`、`MCtrl` 各自调用 `DECODE_INSTRUCTIONS(IR, valid)`，以本级指令编码和有效位生成 `ins_add` 等指令信号。多个定义匹配时按源码顺序选择首个定义。宏内的译码表达式与控制器共用等价的指令切片和中间信号。

用 `--emit=ir` 查看带位宽、符号、阶段的表达式图。`%N` 表示值编号，`#N` 表示有序副作用，`fit` 标记赋值的位宽上下文。用 `--emit=deps` 查看译码优先级、GPR 读号、`Tuse`、跨级值、候选 bitmap 及 Promise 的 `ready_by`。仅依据 PC 或指令编码的读条件可以提前选择读口；依赖 GPR 或内存的条件采用保守上界。

P5 工程的顶层为 `mips(input clk, reset)`，使用 `FDreg`、`DEreg`、`EMreg`、`MWreg` 连接各级。`DCtrl`、`ECtrl`、`MCtrl` 各自读取本级 IR，用 `ins_add` 这样的单比特信号选择控制逻辑。同一级中等价的指令切片和控制表达式只生成一次。`DCtrl` 提供各使用级的 GPR 请求，`STALL` 根据请求和较早进入流水线的指令的 Promise 决定是否停拍。工程包含 IM、DM、RF 和 P5 测试平台。IM 从 `0x3000` 开始，容量 4,096 字。DM 有 3,072 字。复位清零 DM 和 GPR。已计算的普通跨级值按照使用级传递，尚未消费的 GPR 操作数还可接受后续旁路。

P6 工程共用相同的四个流水寄存器、三个分级控制器、译码宏、RF 和 Promise 机制，另有独立 MDU。顶层端口为 `clk`、`reset`、`i_inst_rdata[31:0]`、`m_data_rdata[31:0]` 输入，以及 `i_inst_addr[31:0]`、`m_data_addr[31:0]`、`m_data_wdata[31:0]`、`m_data_byteen[3:0]`、`m_inst_addr[31:0]`、`w_grf_we`、`w_grf_addr[4:0]`、`w_grf_wdata[31:0]`、`w_inst_addr[31:0]` 输出。存储器由外部提供，CPU 内不生成 IM、DM，写入日志由 testbench 根据顶层端口输出。P6 的 CPU 文件不包含 `$display`。

随附的 P6 testbench 与提供的 `mips_tb.v` 原文一致，测试平台模块名为 `mips_txt`。存储器容量由该外部测试平台决定，其中指令与数据数组各有 4,096 字。

一次编译读取一个输入文件。语言范围为定宽组合逻辑与指令级副作用，其中循环须在编译期展开。语言不提供用户函数、数组、`case`、`while`、中断、异常或用户自定义的跨指令状态。向量宽度上限为 1,048,576 位。编译期常量计算支持至多 64 位，更宽的定宽计算可在 Verilog 中求值。运行期路径和写回目标唯一性无法静态证明时，程序仍须满足上述约束。

