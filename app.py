"""
WC-VSM What-If Simulator
------------------------
Final year project tool: Waste-Cost Value Stream Map (WC-VSM) + 5 Whys + LCA.

What it does:
1. You enter each process step of an activity (for example plastering) with the
   material used, the material wasted, its rate (Rs/kg) and its emission factor
   (kgCO2e/kg).
2. You choose which lean tools to apply at each step.
3. The app shows the CURRENT state and the predicted FUTURE state side by side:
   waste (kg), waste cost (Rs) and embodied carbon of the waste (kgCO2e),
   as numbers, charts and a WC-VSM flow diagram.

Run it with:   streamlit run app.py
"""

import io

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------------------
# 1. DEFAULT DATA  (SAMPLE VALUES - replace with your own site data)
# ---------------------------------------------------------------------------

# Each row is one process step of the activity.
DEFAULT_STEPS = pd.DataFrame(
    [
        # step,                     material,              used kg, waste kg, Rs/kg, kgCO2e/kg, root cause (5 Whys)
        ["Material storage",        "Cement",                 1000,      15,   8.0,  0.91,  "Bags stored on wet floor, no cover"],
        ["Mortar mixing",           "Cement mortar 1:4",      4000,     120,   2.5,  0.17,  "No measuring box, mixed by guess"],
        ["Transport to wall",       "Cement mortar 1:4",      3880,      60,   2.5,  0.17,  "Leaking pans, long uneven path"],
        ["Dashing / application",   "Cement mortar 1:4",      3820,     190,   2.5,  0.17,  "Rebound, no drop sheet to reuse"],
        ["Levelling",               "Cement mortar 1:4",      3630,      80,   2.5,  0.17,  "Extra thickness due to uneven wall"],
        ["Finishing",               "Cement mortar 1:4",      3550,      40,   2.5,  0.17,  "Mortar set before use, batch too big"],
    ],
    columns=[
        "Step",
        "Material",
        "Quantity used (kg)",
        "Waste (kg)",
        "Rate (Rs/kg)",
        "Emission factor (kgCO2e/kg)",
        "Root cause (5 Whys)",
    ],
)

# Lean tools and the % of waste each one is EXPECTED to remove at a step
# where it is applied. These are starting assumptions: change them in the
# sidebar and quote your source (literature or your own site trial).
DEFAULT_LEAN_TOOLS = {
    "5S (sort, set in order, shine...)": 20,
    "Kanban (pull, order only what is needed)": 15,
    "Just-in-Time (JIT) delivery": 25,
    "Poka-yoke (mistake proofing, e.g. measuring box)": 40,
    "Standard work / training": 20,
    "Last Planner System (LPS)": 15,
}

# Which tools are ticked for each step at the start (you can change them).
DEFAULT_SELECTION = {
    "Material storage": ["5S (sort, set in order, shine...)", "Kanban (pull, order only what is needed)"],
    "Mortar mixing": ["Poka-yoke (mistake proofing, e.g. measuring box)"],
    "Transport to wall": ["5S (sort, set in order, shine...)"],
    "Dashing / application": ["Standard work / training"],
    "Levelling": ["Standard work / training"],
    "Finishing": ["Just-in-Time (JIT) delivery"],
}


# ---------------------------------------------------------------------------
# 2. CALCULATION FUNCTIONS
# ---------------------------------------------------------------------------

def combined_reduction(tool_list, tool_pcts):
    """Combine several lean tools at one step.

    Tools are applied one after another, so two tools of 20% and 40%
    remove 1 - (0.8 x 0.6) = 52% (not 60%). This keeps the total below 100%.
    """
    remaining = 1.0
    for tool in tool_list:
        remaining *= 1 - tool_pcts[tool] / 100
    return 1 - remaining


def simulate(steps, selection, tool_pcts):
    """Return a table with current and future waste, cost and carbon per step."""
    df = steps.copy()
    df["Waste %"] = df["Waste (kg)"] / df["Quantity used (kg)"].replace(0, pd.NA) * 100
    df["Current cost (Rs)"] = df["Waste (kg)"] * df["Rate (Rs/kg)"]
    df["Current carbon (kgCO2e)"] = df["Waste (kg)"] * df["Emission factor (kgCO2e/kg)"]

    df["Lean tools applied"] = [", ".join(t.split(" (")[0] for t in selection.get(s, [])) or "-"
                                for s in df["Step"]]
    df["Reduction %"] = [combined_reduction(selection.get(s, []), tool_pcts) * 100 for s in df["Step"]]

    df["Future waste (kg)"] = df["Waste (kg)"] * (1 - df["Reduction %"] / 100)
    df["Future cost (Rs)"] = df["Future waste (kg)"] * df["Rate (Rs/kg)"]
    df["Future carbon (kgCO2e)"] = df["Future waste (kg)"] * df["Emission factor (kgCO2e/kg)"]

    df["Cost saved (Rs)"] = df["Current cost (Rs)"] - df["Future cost (Rs)"]
    df["Carbon saved (kgCO2e)"] = df["Current carbon (kgCO2e)"] - df["Future carbon (kgCO2e)"]
    return df


def vsm_diagram(df, state):
    """Build a WC-VSM flow diagram (Graphviz DOT text) for 'current' or 'future'."""
    if state == "current":
        waste_col, cost_col, co2_col, colour = "Waste (kg)", "Current cost (Rs)", "Current carbon (kgCO2e)", "#f8d7da"
    else:
        waste_col, cost_col, co2_col, colour = "Future waste (kg)", "Future cost (Rs)", "Future carbon (kgCO2e)", "#d4edda"

    lines = [
        "digraph G {",
        "rankdir=LR;",
        'node [shape=box, style="rounded,filled", fillcolor="#e8f0fe", fontname="Arial", fontsize=11];',
    ]
    for i, row in df.reset_index(drop=True).iterrows():
        step = str(row["Step"]).replace('"', "'")
        lines.append(f'p{i} [label="{step}"];')
        # Waste data box under each process box (the WC-VSM addition)
        label = (f"Waste: {row[waste_col]:.1f} kg\\n"
                 f"Cost: Rs {row[cost_col]:,.0f}\\n"
                 f"CO2e: {row[co2_col]:.1f} kg")
        lines.append(f'w{i} [shape=note, fillcolor="{colour}", fontsize=10, label="{label}"];')
        lines.append(f"p{i} -> w{i} [style=dashed, arrowhead=none];")
        lines.append(f"{{rank=same; p{i}; w{i};}}")
        if i > 0:
            lines.append(f"p{i-1} -> p{i} [penwidth=2];")
    lines.append("}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. PAGE LAYOUT
# ---------------------------------------------------------------------------

st.set_page_config(page_title="WC-VSM What-If Simulator", layout="wide")
st.title("WC-VSM What-If Simulator")
st.caption("Waste-Cost Value Stream Map + 5 Whys + embodied carbon (cradle-to-site). "
           "Sample values are shown: replace them with your site data.")

# ---- Sidebar: project details and lean tool assumptions -------------------
with st.sidebar:
    st.header("Project details")
    activity = st.text_input("Activity", "Internal plastering (12 mm, 1:4)")
    site = st.text_input("Site", "Residential building, Chennai")

    st.header("Lean tool assumptions")
    st.caption("Expected % of waste removed at a step where the tool is applied.")
    tool_pcts = {}
    for tool, pct in DEFAULT_LEAN_TOOLS.items():
        tool_pcts[tool] = st.slider(tool, 0, 90, pct, step=5)

    st.header("Load your own data")
    uploaded = st.file_uploader("CSV with the same columns as the table", type="csv")

# ---- Step 1: input table ---------------------------------------------------
st.subheader(f"1. Current state: {activity}")
st.write(f"Site: {site}. Edit any cell, or add rows at the bottom of the table.")

base = pd.read_csv(uploaded) if uploaded is not None else DEFAULT_STEPS
steps = st.data_editor(base, num_rows="dynamic", width="stretch", key="steps")
steps = steps.dropna(subset=["Step"])
numeric_cols = ["Quantity used (kg)", "Waste (kg)", "Rate (Rs/kg)", "Emission factor (kgCO2e/kg)"]
steps[numeric_cols] = steps[numeric_cols].apply(pd.to_numeric, errors="coerce").fillna(0)

# ---- Step 2: choose lean tools for each step ------------------------------
st.subheader("2. Choose lean tools for each step (what if...?)")
selection = {}
cols = st.columns(2)
for i, step in enumerate(steps["Step"]):
    default = [t for t in DEFAULT_SELECTION.get(step, []) if t in tool_pcts]
    with cols[i % 2]:
        selection[step] = st.multiselect(f"{step}", list(tool_pcts), default=default, key=f"sel_{i}")

result = simulate(steps, selection, tool_pcts)

# ---- Step 3: headline numbers ---------------------------------------------
st.subheader("3. Results: current vs future state")
cur_w, fut_w = result["Waste (kg)"].sum(), result["Future waste (kg)"].sum()
cur_c, fut_c = result["Current cost (Rs)"].sum(), result["Future cost (Rs)"].sum()
cur_e, fut_e = result["Current carbon (kgCO2e)"].sum(), result["Future carbon (kgCO2e)"].sum()


def pct_change(cur, fut):
    return f"-{(cur - fut) / cur * 100:.0f}%" if cur else "0%"


m1, m2, m3 = st.columns(3)
m1.metric("Material waste (kg)", f"{fut_w:,.0f}", pct_change(cur_w, fut_w), delta_color="inverse",
          help=f"Current: {cur_w:,.0f} kg")
m2.metric("Waste cost (Rs)", f"{fut_c:,.0f}", pct_change(cur_c, fut_c), delta_color="inverse",
          help=f"Current: Rs {cur_c:,.0f}")
m3.metric("Embodied carbon of waste (kgCO2e)", f"{fut_e:,.1f}", pct_change(cur_e, fut_e), delta_color="inverse",
          help=f"Current: {cur_e:,.1f} kgCO2e")
st.success(f"Saving with the chosen lean tools: Rs {cur_c - fut_c:,.0f} and "
           f"{cur_e - fut_e:,.1f} kgCO2e for this activity.")

# ---- Step 4: charts --------------------------------------------------------
st.subheader("4. Step-by-step comparison")
tab1, tab2, tab3 = st.tabs(["Waste cost (Rs)", "Waste (kg)", "Carbon (kgCO2e)"])
chart_base = result.set_index("Step")
with tab1:
    st.bar_chart(chart_base[["Current cost (Rs)", "Future cost (Rs)"]], stack=False)
with tab2:
    st.bar_chart(chart_base[["Waste (kg)", "Future waste (kg)"]], stack=False)
with tab3:
    st.bar_chart(chart_base[["Current carbon (kgCO2e)", "Future carbon (kgCO2e)"]], stack=False)

# ---- Step 5: WC-VSM diagrams ----------------------------------------------
st.subheader("5. Waste-Cost Value Stream Maps")
st.markdown("**Current-state WC-VSM**")
st.graphviz_chart(vsm_diagram(result, "current"), width="stretch")
st.markdown("**Future-state WC-VSM**")
st.graphviz_chart(vsm_diagram(result, "future"), width="stretch")

# ---- Step 6: full table and download --------------------------------------
st.subheader("6. Full results table (5 Whys root cause and lean tool per step)")
show_cols = ["Step", "Root cause (5 Whys)", "Lean tools applied", "Waste (kg)", "Waste %",
             "Reduction %", "Future waste (kg)", "Current cost (Rs)", "Future cost (Rs)",
             "Cost saved (Rs)", "Current carbon (kgCO2e)", "Future carbon (kgCO2e)",
             "Carbon saved (kgCO2e)"]
st.dataframe(result[show_cols].round(2), width="stretch", hide_index=True)

buffer = io.StringIO()
result.round(3).to_csv(buffer, index=False)
st.download_button("Download results as CSV (open in Excel)", buffer.getvalue(),
                   file_name="wc_vsm_results.csv", mime="text/csv")

st.caption("Future state values are projections based on the % reductions in the sidebar, "
           "not measured results. Quote the source of each % and emission factor in your report.")
