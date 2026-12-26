# Jane Street / Tiny Tapeout ASIC Competition — Rules

Designs target IHP’s 130nm CMOS5L process through Tiny Tapeout. This file is the official contest constraint set. Implementation details live in `SPEC.md`. Hardware coding rules live in `.cursorrules`.

**Deadline:** January 18th, 2027  
**Target shuttle:** March 2027 CMOS5L Tiny Tapeout shuttle  
**Process / template:** Tiny Tapeout IHP Verilog template, **main branch** (CMOS5L). The separate `cmos5l` branch is no longer needed.  
**Tile size:** `info.yaml` must be set to `8x4`.

---

## 1. The rules

- Designs target IHP 130nm CMOS5L through Tiny Tapeout.
- Entrants start with the Tiny Tapeout IHP Verilog template, which takes a design from RTL to GDS.
- The template **main branch** now targets CMOS5L.
- Tile size in `info.yaml` **must** be `8x4`.
- Submissions **must be open source** so others can use and build on them.
- Work does not need to stay hidden until the deadline; building in public is welcome.
- This is a much bigger project than Jane Street’s earlier reverse-engineering puzzle; **teams are strongly recommended**.
- Designs must be submitted by **January 18th, 2027**.
- Jane Street will pay to tape out the most novel designs on a Tiny Tapeout shuttle, targeting the **March 2027 CMOS5L shuttle**.
- Teammates and other entrants can be found in the competitions channel on the Tiny Tapeout Discord.

---

## 2. How much fits

- An **8x4** allocation is **32 tiles**.
- At approximately **202 µm × 155 µm** per tile, that is about **1.0 mm²** of nominal tile area.
- Rough budget suggested by Jane Street: about **1K logic cells per tile** (~32K cells total for 8x4).
- For instruction memory, **SRAM** can be more area-efficient than flip-flops.
- **IHP SRAM macros are allowed**, including **more than one**, as long as everything fits and passes the Tiny Tapeout precheck.
- Recommended flow:
  1. Run synthesis early.
  2. Check the mapped cell area.
  3. Leave room for clock-tree buffers and routing.
  4. Run the full place-and-route flow to check timing.

---

## 3. Pins, speed, and the board

- Each design gets **24 digital pins**:
  - 8 inputs (`ui_in[7:0]`)
  - 8 outputs (`uo_out[7:0]`)
  - 8 bidirectional (`uio[7:0]`)
  - plus `clk` and `rst_n` (and `ena` from the Tiny Tapeout wrapper)
- There are **no analog pads**.
- Analog or mixed-signal circuits **inside** a design (for example a PLL) are allowed as long as they pass precheck.
- Estimated pad/mux round trip: about **10 ns**.
- Estimated maximum output frequency: about **66 MHz**.
- These speed numbers are **estimates**. No CMOS5L silicon is back yet.
- There is **no clock frequency target**.
- The RP2350 on the demo board generates the clock; **60 MHz is OK**.
- The chip has digital pins only, with **3.3 V I/O** on the demo board.
- Pull-ups, transceivers, or level shifting go on a **Pmod**.
- Flip-flops do **not** start at 0 on an ASIC. Designs **must** use `rst_n` to reach a known state.
- When a design is deselected it is **powered down and loses its state**. The program must be **reloaded** once the design is selected again.

---

## 4. What to submit

Submit:

1. A link to a **public repository** containing:
   - RTL
   - tests
   - a **passing GDS and precheck** from the Tiny Tapeout flow
2. Documentation of the **architecture** and **instruction set**.
3. An **assembler or toolchain** with **example programs**.
4. A write-up of the **verification approach**.

Also:

- A video or demo is **not required**, but Jane Street will look at one if provided.
- **Gate-level simulation is strongly recommended**.
- The Tiny Tapeout flow **must** be used for GDS.
- Designs that hit GitHub Actions’ **6-hour limit** can be hardened locally and submitted with Tiny Tapeout’s **custom GDS action**.
- A final submission form will be added closer to the deadline.

---

## 5. How entries are judged

There is **no fixed weighting**.

**Flexibility is the main criterion:** can the chip be reprogrammed to support protocols it was not designed for?

Beyond that, Jane Street will look at:

- which protocols are demonstrated
- anything unique the architecture makes possible
- how the design was built and verified

A design with **fewer protocols** but a **strong architecture and verification approach** can be competitive.

The **write-up is weighted heavily**, including:

- how easy it is to read
- how clearly it explains any new techniques or flows

---

## 6. Local project mapping

Use these repository files together. This section maps local files. It does not change the contest rules above.

| Concern | Local file |
| --- | --- |
| Official contest rules | [`RULES.md`](RULES.md) (this file; also `rules.md` on case-insensitive filesystems) |
| Architecture, pinout, ISA, verification plan | [`SPEC.md`](SPEC.md) |
| Cursor / RTL / TDD working rules | [`.cursorrules`](.cursorrules) |
| Tile size, top module, pin names, clock | [`info.yaml`](info.yaml) |
| Tiny Tapeout datasheet | [`docs/info.md`](docs/info.md) |
| Architecture explanation | [`docs/architecture.md`](docs/architecture.md) |
| ISA programmer reference | [`docs/isa.md`](docs/isa.md) |
| Host load sequence and demos | [`docs/programming.md`](docs/programming.md) |
| Verification write-up | [`docs/verification.md`](docs/verification.md) |
| Assembler / disassembler / upload frames | [`tools/`](tools/) |
| Reloaded IMEM images | [`programs/`](programs/) |
| Golden model and tests | [`sim/`](sim/), [`test/`](test/) |

Hard constraints that override implementation preference:

- `info.yaml` → `tiles: "8x4"`
- Tiny Tapeout IHP template on **main** / CMOS5L
- Synthesizable RTL, explicit `rst_n`, no power-on-zero assumptions
- 8x4 area budget, including optional IHP SRAM macros
- Public repo, passing GDS + precheck, architecture/ISA docs, toolchain + examples, verification write-up

`SPEC.md` rev 1.0 is LUMEN-4 and enables IHP SRAM. Current RTL may still be the rev 0.6 FF-only sequencer until that architecture is implemented. SRAM remains allowed by the contest.
