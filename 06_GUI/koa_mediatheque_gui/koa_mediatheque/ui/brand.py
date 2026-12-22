"""Local Facet identity and small, optional display enhancement."""
from pathlib import Path
import inspect

ASSETS = Path(__file__).resolve().parents[2] / "assets"
LOGO = ASSETS / "logo_k.png"

# Streamlit's standard wide layout is retained. This only reduces unused
# outer margins on known main containers; unknown versions retain defaults.
SPACING = """
<style>
[data-testid="stMainBlockContainer"],
main .block-container {
    padding-top: 3.8rem;
    padding-bottom: 2rem;
    padding-left: clamp(1rem, 2.7vw, 2.5rem);
    padding-right: clamp(1rem, 2.7vw, 2.5rem);
}
@media (max-width: 700px) {
    [data-testid="stMainBlockContainer"], main .block-container {
        padding-left: 1rem; padding-right: 1rem;
    }
}
</style>
"""

def render_identity(st):
    """Keep the native logo when Streamlit supports a link, including in collapsed mode."""
    url = "http://127.0.0.1:47653/"
    params = inspect.signature(st.logo).parameters if hasattr(st, "logo") else {}
    if LOGO.is_file() and "link" in params:
        options = {"size": "large"} if "size" in params else {}
        st.logo(str(LOGO), link=url, **options)
    else:
        # Only the fixed, bundled mark is embedded. No catalogue values enter this link.
        if LOGO.is_file():
            from base64 import b64encode
            png = b64encode(LOGO.read_bytes()).decode("ascii")
        else:
            # Built-in symbol for text-only source distributions.
            png = (
                "iVBORw0KGgoAAAANSUhEUgAAAC4AAAAUCAYAAADyWA/8AAACzElEQVR42s2Vz29UVRTHP+f2DVjeKB"
                "0C2GjKtKhhgfwHEDYQ48YFhEQ3NISZYdoGEkBDAsGEGNKFhQKhM51OgSUrt7pz2YVxJRsSjSLFVI2G"
                "TtB5tDPvfllMUeOP0Jl5JZ7kJu/lvu/7fu55552DJFa7Bo7li9li/mA7mmetVwqFzdli7mK7OkcbIa"
                "c5UHl7Pv8yCUXQ4y9JpNrVtQU+X6p+Jfg0DjSTBPTAaGEvcDBlwcSaggN4gnNg+7KjuUPdQL9x4sR6"
                "J00LK39TLv+85uDz5fIPmF1FVnp9ZGRrp+CNRnQe2BY0NNGJ3nUi6l2Kx4G4SfNKJ/rto0d3CN6XWe"
                "nbavWn5wZ+98aNR8guCt4bLOYPtKO1CxdcjM0C3sV2udMv5joVbpFNg76WMTWQy21arW7bj/N5ZLsF"
                "pXuVysJzB/+yUmkgOwv0u9TqMjc0dqQfbByoB00+7ubndt2I71dmPwHmgOHB0cLbz5wDvmcSyHRT24"
                "mAS5JHJ1cuq0Mnj/T9Z4mMFN4S9i7w2zr1dJXtrsFb7XH2C8Ft4FW/FIz/66A5darX0BSAYLKTvp04"
                "OIBvcgaoI45li/n9/zCJHn0IvIZYNEtNJuGZCPiDavWBwRXAMM1sHRtL/1kiuTeB0wAyJr4vlR7+b8"
                "AB6m7dOLAANtgbL3/0tGcbNg2kgF82LPtrSfmZpKTeRXakkAfNAN6c7ZH3u2iBY9IH96ZnJ5LySizj"
                "APd/XbwJ3AGcPJ+BXV/ZWog3vDSVpFfXGe8/fDhMh2HYsOU0uAziODD8t8c+l/wZC3oifBzB+ocuiq"
                "Lvbt163DH40NjRrG/aTjmFYBlJoTMXyvs05vqQQhmhwYvARiAt/rjvA6ybUQAsAnUgAmqt7mQRRg1U"
                "x4jwqpnZ7xiPBTVJc0HcZBjjHdTyNwxJYLa0IvwrWQ2oGWscJgdkgAwCzNDTY7YYX3gCgF2RFDNsRC"
                "4AAAAASUVORK5CYII="
            )
        mark = f'<img width="92" alt="kOA" src="data:image/png;base64,{png}">'
        st.sidebar.markdown(
            f'<a href="{url}" target="_blank" rel="noopener noreferrer" '
            f'aria-label="Ouvrir Wormhole" title="Ouvrir Wormhole">{mark}</a>',
            unsafe_allow_html=True,
        )
    st.markdown(SPACING, unsafe_allow_html=True)

def plain_markdown(value):
    """Display untrusted catalogue text without allowing Markdown links or images."""
    import re
    # Treat all ASCII punctuation meaningful to Markdown as literal.
    return re.sub(r"([\\`*_{}\[\]<>()#+.!|~$-])", r"\\\1", str(value or ""))
