`ifndef ACCEL_VH
`define ACCEL_VH
// ============================================================
// accel.vh  (Verilog-2001)
// ------------------------------------------------------------
// 脉动阵列 GEMM 加速器的全局参数/宏。
//
// 设计意图：
//   - 将绝大多数尺寸参数放在本头文件中，这样修改 P / TM / TN / K_MAX
//     时只需改这个文件（以及极少量循环边界代码）。
//
// 关键架构假设：
//   - 输出驻留型脉动 MAC 阵列（A 向右流动，B 向下流动）
//   - 结果卸载：脉动排空（psum 菊链，下移输出）
//
// 工具链约束：
//   - 仅使用 Verilog-2001（兼容 OpenLane），不使用 SystemVerilog。
// ============================================================


// ------------------------
// 用户可配置尺寸
//   （可通过编译器 -D 或在包含本头文件前覆盖）
// ------------------------
`ifndef ACCEL_TM
`define ACCEL_TM 8
`endif

`ifndef ACCEL_TN
`define ACCEL_TN 8
`endif

`ifndef ACCEL_K_MAX
`define ACCEL_K_MAX 8
`endif

// 并行度 P（为实现完整分块，必须整除 ACCEL_TM 和 ACCEL_TN）
`ifndef ACCEL_P
`define ACCEL_P 4
`endif


// ------------------------
// 数据位宽（需要时可覆盖）
// ------------------------
`ifndef ACCEL_A_W
`define ACCEL_A_W 8
`endif

`ifndef ACCEL_B_W
`define ACCEL_B_W 8
`endif

`ifndef ACCEL_PSUM_W
`define ACCEL_PSUM_W 32
`endif

// 乘积位宽：intA * intB -> (A_W + B_W) 位
`ifndef ACCEL_PROD_W
`define ACCEL_PROD_W (`ACCEL_A_W + `ACCEL_B_W)
`endif


// ------------------------
// 辅助宏：Verilog-2001 常量版 clog2
//   对 x>=1 返回 ceil(log2(x))，最小返回 1。
//   若规模超过 2^16，请扩展该表。
// ------------------------
`define ACCEL_CLOG2(x) \
    ((x) <= 2      ? 1  : \
     (x) <= 4      ? 2  : \
     (x) <= 8      ? 3  : \
     (x) <= 16     ? 4  : \
     (x) <= 32     ? 5  : \
     (x) <= 64     ? 6  : \
     (x) <= 128    ? 7  : \
     (x) <= 256    ? 8  : \
     (x) <= 512    ? 9  : \
     (x) <= 1024   ? 10 : \
     (x) <= 2048   ? 11 : \
     (x) <= 4096   ? 12 : \
     (x) <= 8192   ? 13 : \
     (x) <= 16384  ? 14 : \
     (x) <= 32768  ? 15 : \
     16)


// ------------------------
// 缓冲区深度（推导值）
// ------------------------
`define ACCEL_A_DEPTH (`ACCEL_TM * `ACCEL_K_MAX)
`define ACCEL_B_DEPTH (`ACCEL_K_MAX * `ACCEL_TN)
`define ACCEL_C_DEPTH (`ACCEL_TM * `ACCEL_TN)


// ------------------------
// 地址位宽（推导值；可覆盖）
// ------------------------
`ifndef ACCEL_A_ADDR_W
`define ACCEL_A_ADDR_W (`ACCEL_CLOG2(`ACCEL_A_DEPTH)) // 单个地址位宽
`endif

`ifndef ACCEL_B_ADDR_W
`define ACCEL_B_ADDR_W (`ACCEL_CLOG2(`ACCEL_B_DEPTH))
`endif

`ifndef ACCEL_C_ADDR_W
`define ACCEL_C_ADDR_W (`ACCEL_CLOG2(`ACCEL_C_DEPTH))
`endif


// ------------------------
// 索引位宽（推导值；可覆盖）
// ------------------------
`ifndef ACCEL_M_W
`define ACCEL_M_W (`ACCEL_CLOG2(`ACCEL_TM))
`endif

`ifndef ACCEL_N_W
`define ACCEL_N_W (`ACCEL_CLOG2(`ACCEL_TN))
`endif

`ifndef ACCEL_K_W
`define ACCEL_K_W (`ACCEL_CLOG2(`ACCEL_K_MAX))
`endif

// P×P 块内的行偏移（0..P-1）
`ifndef ACCEL_ROW_OFF_W
`define ACCEL_ROW_OFF_W (`ACCEL_CLOG2(`ACCEL_P))
`endif


// ------------------------
// 脉动时序（推导值）
// ------------------------
`define ACCEL_SYSTOLIC_FILL   ((`ACCEL_P) - 1)
`define ACCEL_SYSTOLIC_DRAIN  ((`ACCEL_P) - 1)

// 单个 P×P 块的步进事件计数：
//   MAC_CYCLES = K_MAX + 2*(P-1) + 1
`define ACCEL_MAC_CYCLES      ((`ACCEL_K_MAX) + 2*((`ACCEL_P) - 1) + 1) // +1 是为了确保最后一个 psum 输出

// 卸载周期：下移 P 次以流式输出 P 行
`define ACCEL_UNLOAD_CYCLES   (`ACCEL_P)


// ------------------------
// 计数器位宽（推导值；可覆盖）
// ------------------------
`ifndef ACCEL_MAC_T_W
`define ACCEL_MAC_T_W (`ACCEL_CLOG2(`ACCEL_MAC_CYCLES))
`endif

`ifndef ACCEL_UNLOAD_T_W
`define ACCEL_UNLOAD_T_W (`ACCEL_CLOG2(`ACCEL_UNLOAD_CYCLES))
`endif


// ------------------------
// 扁平总线位宽（推导值）
// ------------------------
`define ACCEL_A_RD_ADDR_FLAT_W (`ACCEL_P * `ACCEL_A_ADDR_W)
`define ACCEL_B_RD_ADDR_FLAT_W (`ACCEL_P * `ACCEL_B_ADDR_W)

`define ACCEL_A_RD_DATA_FLAT_W (`ACCEL_P * `ACCEL_A_W)
`define ACCEL_B_RD_DATA_FLAT_W (`ACCEL_P * `ACCEL_B_W)

// 边界注入向量（左侧/顶部）
`define ACCEL_A_VEC_W (`ACCEL_P * `ACCEL_A_W)
`define ACCEL_B_VEC_W (`ACCEL_P * `ACCEL_B_W)

// 完整 P×P psum 扁平化（行优先）。
`define ACCEL_PSUM_FLAT_W (`ACCEL_P * `ACCEL_P * `ACCEL_PSUM_W)

// 底行 psum 扁平化（P 个元素）
`define ACCEL_PSUM_ROW_FLAT_W (`ACCEL_P * `ACCEL_PSUM_W)

// 核心 -> 数据通路 行流位宽（一个分块的一行）
`define ACCEL_C_ROW_FLAT_W (`ACCEL_P * `ACCEL_PSUM_W)


// ------------------------
// 切片宏（通道 0 位于 LSB）
// ------------------------
`define ACCEL_LANE(bus, i, w)        (bus[((i)*(w)) +: (w)])

`define ACCEL_A_ADDR_LANE(bus, i)    (bus[((i)*`ACCEL_A_ADDR_W) +: `ACCEL_A_ADDR_W])
`define ACCEL_B_ADDR_LANE(bus, i)    (bus[((i)*`ACCEL_B_ADDR_W) +: `ACCEL_B_ADDR_W])

`define ACCEL_A_DATA_LANE(bus, i)    (bus[((i)*`ACCEL_A_W) +: `ACCEL_A_W])
`define ACCEL_B_DATA_LANE(bus, i)    (bus[((i)*`ACCEL_B_W) +: `ACCEL_B_W])

// psum_flat 行优先：索引 = i*P + j
`define ACCEL_PSUM_LANE(bus, i, j)   (bus[(((i)*`ACCEL_P + (j))*`ACCEL_PSUM_W) +: `ACCEL_PSUM_W])

// 底行/行流通道（j = 0..P-1）
`define ACCEL_PSUM_ROW_LANE(bus, j)  (bus[((j)*`ACCEL_PSUM_W) +: `ACCEL_PSUM_W])


// ------------------------
// 地址映射（线性，由尺寸推导）
// ------------------------
`define ACCEL_ADDR_A(m, k)  (((m) * (`ACCEL_K_MAX)) + (k))
`define ACCEL_ADDR_B(k, n)  (((k) * (`ACCEL_TN))    + (n))
`define ACCEL_ADDR_C(m, n)  (((m) * (`ACCEL_TN))    + (n))


// ------------------------
// 符号扩展辅助宏
// ------------------------
`define ACCEL_SEXT(val, in_w, out_w)  ({{((out_w)-(in_w)){val[(in_w)-1]}}, (val)})

// 常见场景：乘积 -> psum
`define ACCEL_PROD_TO_PSUM(x)         `ACCEL_SEXT(x, `ACCEL_PROD_W, `ACCEL_PSUM_W)

// 兼容旧版本的辅助宏（假定 16->32）
`define ACCEL_SEXT16_TO32(x)          ({{16{x[15]}}, (x)})

`endif
