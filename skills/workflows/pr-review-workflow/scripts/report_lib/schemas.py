"""The shape of every JSON kind, its reading limits and one valid example each."""

from __future__ import annotations

from dataclasses import dataclass, field

KINDS = ("review", "reading-guide", "findings", "answers", "rectifications", "qa")
SEVERITIES = ("blocking", "should fix", "nit")
VERDICTS = ("approve", "request changes", "comment")

LIMITS = {
    "title": 12,
    "problem": 70,
    "introducedBy": 45,
    "evidence": 60,
    "fix": 60,
    "note": 40,
    "related.how": 25,
    "objection": 30,
    "verdict.reason": 30,
    "guide.title": 10,
    "guide.items": 8,
    "guide.excerpts": 3,
    "guide.explanation": 70,
    "appendix.total": 300,
    "lead": 35,
    "body": 80,
    "points": 30,
    "points.count": 5,
    "did": 25,
    "caption": 25,
    "qa.summary": 40,
    "judgement.reason": 30,
    "proposal.reason": 40,
    "proposal.evidence": 60,
}


@dataclass(frozen=True)
class Text:
    limit: int | None = None
    blocks: bool = False
    refs: bool = True


@dataclass(frozen=True)
class Plain:
    allow_empty: bool = False


@dataclass(frozen=True)
class Reference:
    pass


@dataclass(frozen=True)
class Flag:
    pass


@dataclass(frozen=True)
class Whole:
    pass


@dataclass(frozen=True)
class Choice:
    options: tuple[str, ...]


@dataclass(frozen=True)
class Nullable:
    inner: object


@dataclass(frozen=True)
class Seq:
    item: object
    min: int = 0
    max: int | None = None


@dataclass(frozen=True)
class Mapping:
    pass


@dataclass(frozen=True)
class Shape:
    fields: dict = field(default_factory=dict)
    optional: frozenset = frozenset()
    rule: str | None = None


def _text(name):
    return Text(LIMITS[name])


def _text_with_blocks(name):
    return Text(LIMITS[name], blocks=True)


def _inline(limit=None):
    return Text(limit, refs=False)


PROPOSAL_ACTIONS = ("withdraw", "correct", "add")

RELATED = Shape({"to": Plain(), "how": _text("related.how")})

FINDING = Shape(
    {
        "id": Plain(),
        "source": Choice(("agent", "owner")),
        "severity": Choice(SEVERITIES),
        "placement": Choice(("inline", "main comment")),
        "title": _inline(LIMITS["title"]),
        "location": Nullable(Reference()),
        "related": RELATED,
        "problem": _text_with_blocks("problem"),
        "introducedBy": _text_with_blocks("introducedBy"),
        "evidence": _text_with_blocks("evidence"),
        "fix": _text_with_blocks("fix"),
        "note": _text_with_blocks("note"),
        "objection": _text("objection"),
    },
    optional=frozenset({"related", "problem", "introducedBy", "evidence", "fix", "note", "objection"}),
    rule="finding",
)


def _question(with_follow_ups):
    fields = {
        "id": Plain(),
        "batch": Whole(),
        "from": Choice(("owner", "drafter")),
        "question": _inline(),
        "lead": _text("lead"),
        "body": Seq(_text_with_blocks("body"), min=1, max=2),
        "points": Seq(_text_with_blocks("points"), max=LIMITS["points.count"]),
    }
    optional = {"points"}
    if with_follow_ups:
        fields["followUps"] = Seq(_question(False))
        optional.add("followUps")
    return Shape(fields, optional=frozenset(optional))


SCHEMAS = {
    "review": Shape({
        "pr": Shape({"number": Whole(), "title": Plain(), "url": Plain()}),
        "worktree": Plain(),
        "checkout": Plain(),
        "qa": Flag(),
        "rounds": Seq(Shape({"n": Whole(), "head": Plain(), "base": Plain(), "skipped": Seq(Plain())})),
        "decisions": Seq(Shape({
            "round": Whole(),
            "kind": Choice(("drop", "severity", "verdict")),
            "finding": Nullable(Plain()),
            "value": Nullable(Plain()),
            "date": Plain(),
        }, rule="decision")),
    }, optional=frozenset({"qa"})),
    "reading-guide": Shape(
        {
            "items": Seq(
                Shape({
                    "title": _inline(LIMITS["guide.title"]),
                    "excerpts": Seq(
                        Shape(
                            {
                                "ref": Reference(),
                                "side": Choice(("head", "base")),
                                "explanation": _text("guide.explanation"),
                                "findings": Seq(Plain()),
                            },
                            optional=frozenset({"side", "findings"}),
                        ),
                        min=1,
                        max=LIMITS["guide.excerpts"],
                    ),
                }),
                min=1,
                max=LIMITS["guide.items"],
            ),
            "appendix": Seq(Shape(
                {"title": Plain(), "term": Plain(), "text": Text(blocks=True)}, optional=frozenset({"term"}))),
        },
        rule="reading-guide",
    ),
    "findings": Shape(
        {
            "findings": Seq(FINDING),
            "earlier": Seq(Shape({"id": Plain(), "round": Whole(), "state": Choice(("resolved", "standing"))})),
            "verdict": Shape({
                "value": Choice(VERDICTS),
                "reason": _text("verdict.reason"),
            }),
            "judgement": Seq(Shape({
                "proposal": Plain(),
                "action": Choice(PROPOSAL_ACTIONS),
                "target": Plain(),
                "outcome": Choice(("accepted", "rejected")),
                "reason": _text("judgement.reason"),
            })),
        },
        optional=frozenset({"earlier", "judgement"}),
        rule="unique-findings",
    ),
    "answers": Shape({"questions": Seq(_question(True))}, rule="unique-questions"),
    "rectifications": Shape(
        {
            "proposals": Seq(Shape(
                {
                    "id": Plain(),
                    "source": Choice(("agent", "owner")),
                    "action": Choice(PROPOSAL_ACTIONS),
                    "target": Plain(),
                    "reason": _text_with_blocks("proposal.reason"),
                    "evidence": _text_with_blocks("proposal.evidence"),
                    "finding": Nullable(FINDING),
                },
                rule="proposal",
            )),
        },
        rule="unique-proposals",
    ),
    "qa": Shape({
        "verdict": Choice(("CLEAN", "BUGS FOUND", "QA cannot proceed")),
        "summary": _text("qa.summary"),
        "checks": Seq(Shape(
            {
                "criterion": _inline(),
                "result": Choice(("passed", "failed", "not run")),
                "did": _text_with_blocks("did"),
                "screenshot": Nullable(Plain()),
                "caption": _text("caption"),
            },
            optional=frozenset({"caption"}),
            rule="check",
        )),
        "environment": Mapping(),
    }),
}

EXAMPLE_FINDING = {
    "id": "F1",
    "source": "agent",
    "severity": "should fix",
    "placement": "inline",
    "title": "Refresh skips the expiry check",
    "location": "src/auth/session.ts:42-57|refreshSession",
    "problem": "`refreshSession` returns the cached token without comparing its expiry, "
               "so a **stale** token is reused after a long idle period.",
    "introducedBy": "The caching change moved the expiry comparison into the login path only.",
    "evidence": "`refreshSession` returns `cache.token` at once; the only expiry check sits in "
                "[[src/auth/login.ts:18]].",
    "fix": "Compare the expiry before returning the cached token, and fetch a new one when it has passed:\n"
           "```ts\n"
           "if (cache.entry.expiresAt <= Date.now()) {\n"
           "  cache.entry = await fetchEntry();\n"
           "}\n"
           "```",
}

EXAMPLES = {
    "review": {
        "pr": {"number": 412, "title": "Cache the session token", "url": "https://example.test/acme/app/pull/412"},
        "worktree": "../worktrees/app/pr-412",
        "checkout": "../app",
        "qa": True,
        "rounds": [{"n": 1, "head": "3fa9c01", "base": "main", "skipped": ["package-lock.json"]}],
        "decisions": [{"round": 1, "kind": "severity", "finding": "F2", "value": "nit", "date": "2026-12-14"}],
    },
    "reading-guide": {
        "items": [
            {
                "title": "Refresh answers from the cache",
                "excerpts": [
                    {
                        "ref": "src/auth/session.ts:42-49",
                        "explanation": "`refreshSession` used to ask the server every time. It now returns the "
                                       "cached token when there is one, which is why the expiry has to be checked "
                                       "somewhere else.",
                    },
                    {
                        "ref": "src/auth/login.ts:14-18",
                        "side": "base",
                        "explanation": "That somewhere is only the login path: the comparison that ran on every "
                                       "refresh is removed here and kept in `login` alone.",
                    },
                ],
            },
        ],
        "appendix": [
            {"title": "Token lifetime", "text": "Tokens last one hour; the cache keeps them in memory only."},
            {"title": "The token cache", "term": "TokenCache",
             "text": "An in-memory map from session id to token that every request reads."},
        ],
    },
    "findings": {
        "findings": [
            EXAMPLE_FINDING,
            {
                "id": "F2",
                "source": "agent",
                "severity": "nit",
                "placement": "inline",
                "title": "Unclear variable name",
                "location": "src/auth/login.ts:9",
                "note": "Rename `tmp` to `loginResult`; it is used well beyond the first line.",
            },
        ],
        "earlier": [{"id": "F7", "round": 1, "state": "standing"}],
        "verdict": {"value": "request changes", "reason": "A stale token can be sent after a long idle period."},
        "judgement": [{
            "proposal": "P1",
            "action": "withdraw",
            "target": "F2",
            "outcome": "rejected",
            "reason": "The style guide asks for descriptive names, so `tmp` is not the team convention.",
        }],
    },
    "answers": {
        "questions": [{
            "id": "Q1",
            "batch": 1,
            "from": "owner",
            "question": "Why does the cache never expire?",
            "lead": "It does expire, but only when the login path runs.",
            "body": ["`refreshSession` never compares the expiry, so the cache keeps a token until a new login. "
                     "The whole path is two lines:\n```ts\nif (cache.token) return cache.token;\nreturn login();\n```"],
            "points": ["Expiry is checked in [[src/auth/login.ts:18]] only."],
            "followUps": [{
                "id": "Q2",
                "batch": 1,
                "from": "owner",
                "question": "Is that the same problem as F1?",
                "lead": "Yes, it is the same missing check.",
                "body": ["F1 describes the same path from the refresh side."],
            }],
        }],
    },
    "rectifications": {
        "proposals": [
            {
                "id": "P1",
                "source": "agent",
                "action": "withdraw",
                "target": "F2",
                "reason": "The name is already the team convention.",
                "evidence": "See [[src/auth/login.ts:9]] and the style guide.",
                "finding": None,
            },
            {
                "id": "P2",
                "source": "owner",
                "action": "add",
                "target": "O1",
                "reason": "The owner pointed at a missing test.",
                "evidence": "No test in [[test/session.test.ts:1]] covers an expired token.",
                "finding": {
                    "id": "O1",
                    "source": "owner",
                    "severity": "nit",
                    "placement": "main comment",
                    "title": "No test for expiry",
                    "location": None,
                    "note": "Add a test that refreshes with an expired token.",
                },
            },
        ],
    },
    "qa": {
        "verdict": "BUGS FOUND",
        "summary": "The login works, but an expired session is not refreshed.",
        "checks": [
            {
                "criterion": "A signed-in user can open the dashboard",
                "result": "passed",
                "did": "Signed in and opened the dashboard.",
                "screenshot": "qa/login.png",
                "caption": "The dashboard shows the user's name.",
            },
            {
                "criterion": "An expired session is refreshed",
                "result": "failed",
                "did": "Shortened the token lifetime, waited past the expiry and reloaded:\n"
                       "```sh\nTOKEN_TTL=5 npm run dev\n```",
                "screenshot": None,
            },
        ],
        "environment": {"browser": "Chromium 120", "build": "pr-412"},
    },
}
