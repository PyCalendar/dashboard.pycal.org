"""Check the limit of the columns in a running container, as ``make docker-test`` does.

Usage: ``docker exec -i <container> python - < scripts/check_columns_limit.py``. It asks nginx in
the container (``PORT``) for pages with ``col=`` many times in a row: visitors who are not signed in
get 429 and the page busy.html beyond the limit, people with a session and other pages never.
"""

import os
import sys
import urllib.error
import urllib.request

BASE = f"http://127.0.0.1:{os.environ.get('PORT', '5000')}"
HOST = os.environ.get("ALLOWED_HOSTS", "localhost").split(",")[0]
TIMES = 20


def status(path: str, cookie: str = "") -> tuple[int, str, str]:
    """Ask nginx for a page.

    Parameters:
        path: The path with its query, such as ``/?col=x``.
        cookie: The header Cookie, empty for a visitor who is not signed in.

    Returns:
        The status, the header Retry-After and the text of the answer.
    """
    request = urllib.request.Request(BASE + path, headers={"Host": HOST})
    if cookie:
        request.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, answer.headers.get("Retry-After", ""), ""
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Retry-After", ""), error.read().decode()


def main() -> int:
    """Check the three kinds of requests.

    Returns:
        0 when nginx limits only the columns of visitors who are not signed in, else 1.
    """
    visitors = [status("/?col=status~applies~open") for _ in range(TIMES)]
    signed_in = [status("/?col=status~applies~open", "sessionid=x") for _ in range(TIMES)]
    other = [status("/?page=2") for _ in range(TIMES)]
    refused = [answer for answer in visitors if answer[0] == 429]
    problems = []
    if not refused:
        problems.append(f"no 429 for {TIMES} requests with col= in a row: {visitors}")
    elif "Too many visitors choose columns" not in refused[0][2] or refused[0][1] != "60":
        problems.append(f"429 without busy.html and Retry-After 60: {refused[0]}")
    if any(code == 429 for code, _, _ in signed_in + other):
        problems.append("429 for people with a session or for pages without col=")
    for problem in problems:
        print(problem)
    print(f"columns limit: {len(refused)} of {TIMES} refused, the others answered")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
