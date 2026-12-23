"""Quote the @names in a review before it is posted."""

import importlib.util
import os
import sys

# Where quote-mentions.py is, in the checkout of this repository that holds the action.
QUOTE_MENTIONS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows", "scripts", "quote-mentions.py"
)


def quote_mentions(text: str) -> str:
    """Put each `@name` outside code into a code element, so that it notifies nobody (gha#2656).

    A failure here must not cost the review, so it returns the text unchanged.
    """
    try:
        spec = importlib.util.spec_from_file_location("quote_mentions_script", QUOTE_MENTIONS)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.quote_mentions(text)
    except Exception as err:
        print(f"::warning::Could not quote the @names in the review ({err}).", file=sys.stderr)
        return text
