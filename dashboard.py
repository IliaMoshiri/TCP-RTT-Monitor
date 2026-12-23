import pandas as pd
import streamlit as st

from pathlib import Path
from session_stats import CSV_FIELDS


RESULTS_FILE = Path(__file__).parent / "results.csv"
REFRESH_INTERVAL = 3


def load_results():
    """Read session statistics from the CSV file."""

    if not RESULTS_FILE.exists():
        return pd.DataFrame(columns=CSV_FIELDS)

    try:
        data = pd.read_csv(
            RESULTS_FILE,
            dtype={
                "client_id": str,
                "session_id": str
            },
            keep_default_na=False,
            na_values=[""]
        )

    except (
        OSError,
        UnicodeError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError
    ):
        return pd.DataFrame(columns=CSV_FIELDS)

    if not all(
        field in data.columns
        for field in CSV_FIELDS
    ):
        return pd.DataFrame(columns=CSV_FIELDS)

    # Convert statistical columns to numeric values.
    for field in CSV_FIELDS[2:]:
        data[field] = pd.to_numeric(
            data[field],
            errors="coerce"
        )

    return data[CSV_FIELDS]


def filter_results(data, selected_client):
    """Filter sessions by client ID."""

    if selected_client is None:
        return data.copy()

    return data[
        data["client_id"] == selected_client
    ].copy()


def sort_results(data, sort_order):
    """Sort sessions by average RTT."""

    if sort_order == "Lowest RTT first":

        return data.sort_values(
            by="avg_rtt_ms",
            ascending=True,
            na_position="last"
        )

    if sort_order == "Highest RTT first":

        return data.sort_values(
            by="avg_rtt_ms",
            ascending=False,
            na_position="last"
        )

    return data


def show_metrics(data):
    """Display overall performance statistics."""

    successful = int(
        data["successful_pings"].sum()
    )

    lost = int(
        data["lost_pings"].sum()
    )

    retransmissions = int(
        data["retransmissions"].sum()
    )

    average_jitter = data["jitter_ms"].mean()

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Successful Pings",
        successful
    )

    col2.metric(
        "Lost Pings",
        lost
    )

    col3.metric(
        "Retransmissions",
        retransmissions
    )

    if pd.isna(average_jitter):
        jitter_text = "N/A"

    else:
        jitter_text = f"{average_jitter:.2f} ms"

    col4.metric(
        "Average Jitter",
        jitter_text
    )


def aggregate_clients(data):
    """Combine multiple sessions belonging to each client."""

    records = []

    for client_id, sessions in data.groupby(
        "client_id",
        sort=False
    ):

        total = sessions["total_pings"].sum()
        lost = sessions["lost_pings"].sum()

        valid_sessions = sessions.dropna(
            subset=[
                "avg_rtt_ms",
                "valid_rtt_samples"
            ]
        )

        sample_count = (
            valid_sessions["valid_rtt_samples"].sum()
        )

        if sample_count > 0:

            average_rtt = (
                (
                    valid_sessions["avg_rtt_ms"]
                    * valid_sessions["valid_rtt_samples"]
                ).sum()
                / sample_count
            )

        else:
            average_rtt = None

        loss_rate = (
            lost / total * 100
            if total > 0 else None
        )

        records.append({
            "client_id": client_id,
            "avg_rtt_ms": average_rtt,
            "packet_loss_rate": loss_rate
        })

    return pd.DataFrame(
        records,
        columns=[
            "client_id",
            "avg_rtt_ms",
            "packet_loss_rate"
        ]
    )


def show_charts(data):
    """Display RTT and packet loss comparison charts."""

    clients = aggregate_clients(data)

    col1, col2 = st.columns(2)

    with col1:

        st.subheader("Average RTT by Client")

        rtt_data = clients.dropna(
            subset=["avg_rtt_ms"]
        )

        if rtt_data.empty:

            st.info("No valid RTT samples available.")

        else:

            st.bar_chart(
                rtt_data.set_index("client_id")[
                    ["avg_rtt_ms"]
                ],
                color="#2563EB"
            )

            st.caption("Average RTT in milliseconds")

    with col2:

        st.subheader("Packet Loss Rate by Client")

        st.bar_chart(
            clients.set_index("client_id")[
                ["packet_loss_rate"]
            ],
            color="#DC2626"
        )

        st.caption("Packet loss rate in percent")


def show_table(data):
    """Display all session statistics."""

    st.subheader("Session Results")

    display_data = data.copy()

    numeric_fields = [
        "packet_loss_rate",
        "avg_rtt_ms",
        "min_rtt_ms",
        "max_rtt_ms",
        "jitter_ms",
        "estimated_rtt_ms",
        "dev_rtt_ms",
        "timeout_ms"
    ]

    display_data[numeric_fields] = (
        display_data[numeric_fields].round(2)
    )

    st.dataframe(
        display_data,
        use_container_width=True,
        hide_index=True
    )


@st.fragment(run_every=REFRESH_INTERVAL)
def render_dashboard():
    """Refresh dashboard data automatically."""

    data = load_results()

    if data.empty:

        st.info(
            "No session results available. "
            "Run the server and at least one client."
        )

        return

    client_ids = sorted(
        data["client_id"].dropna().unique().tolist()
    )

    col1, col2 = st.columns(2)

    with col1:

        selected_client = st.selectbox(
            "Filter by Client ID",
            options=[None] + client_ids,
            format_func=lambda value: (
                "All Clients"
                if value is None else value
            )
        )

    with col2:

        sort_order = st.selectbox(
            "Sort Results",
            options=[
                "Default",
                "Lowest RTT first",
                "Highest RTT first"
            ]
        )

    filtered_data = filter_results(
        data,
        selected_client
    )

    filtered_data = sort_results(
        filtered_data,
        sort_order
    )

    if filtered_data.empty:

        st.warning("No matching sessions found.")

        return

    st.caption(
        f"Clients: "
        f"{filtered_data['client_id'].nunique()} | "
        f"Sessions: {len(filtered_data)}"
    )

    show_metrics(filtered_data)

    st.divider()

    show_charts(filtered_data)

    st.divider()

    show_table(filtered_data)


def main():
    st.set_page_config(
        page_title="TCP RTT Monitor",
        page_icon="📡",
        layout="wide"
    )

    st.title("TCP RTT Monitor")

    st.caption(
        "Network Performance Dashboard | "
        f"Auto-refresh every {REFRESH_INTERVAL} seconds"
    )

    render_dashboard()


if __name__ == "__main__":
    main()