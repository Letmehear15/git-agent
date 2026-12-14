from git_agent.tools.search_book import search_book
from git_agent.tools.read_section import read_section

queries = [
    "How to resolve merge conflicts?",
    "What is the difference between git fetch and git pull?",
    "How to recover a deleted branch?",
]

for query in queries:
    print(f"\nQuestion: {query}")

    results = search_book(query)

    for result in results[:3]:
        print(
            f"  {result['title']} "
            f"({result['score']:.5f})"
        )
