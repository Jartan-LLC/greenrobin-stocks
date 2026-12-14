"""Text normalized for comparison, for the tests that check what a docstring or page says."""


def words(text: str) -> str:
    return " ".join(text.replace('"', "").replace("``", "").split())
