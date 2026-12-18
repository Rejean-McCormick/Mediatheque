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
    """Native navigation logo, or compatible sidebar image on old Streamlit."""
    if LOGO.is_file():
        if hasattr(st, "logo"):
            kwargs = {}
            if "size" in inspect.signature(st.logo).parameters:
                kwargs["size"] = "large"
            st.logo(str(LOGO), **kwargs)
        else:
            st.sidebar.image(str(LOGO), width=112)
    st.markdown(SPACING, unsafe_allow_html=True)

def plain_markdown(value):
    """Display untrusted catalogue text without allowing Markdown links or images."""
    import re
    # Treat all ASCII punctuation meaningful to Markdown as literal.
    return re.sub(r"([\\`*_{}\[\]<>()#+.!|~$-])", r"\\\1", str(value or ""))
