# Try it

Everything here uses fake data in `dev-data\`. Don't use real patient notes or labs yet: the M8 security checklist comes first.

## Start

Double-click `start.cmd` in `C:\MomLLM`. Two windows open:

- **Z Wellness backend:** leave it open. Closing it stops everything.
- **Z Wellness:** type commands here. Wait about 5 seconds before the first one.

The first command that needs a model takes 10–30 seconds while the model loads onto the graphics card.

## 1. Look around

```
momllm status
momllm sources
```

`sources` lists every research source and website, its category, and whether it's on.

## 2. Turn the knob and block things

```
momllm sources lean 10        holistic only
momllm sources lean 7         holistic first (the default)
momllm sources lean 5         balanced
momllm sources lean 0         conventional only
momllm sources block contested
momllm sources block wellnessmama.com
momllm sources allow wellnessmama.com
momllm sources block pubmed
```

You can block a single website, a source such as `pubmed`, or a whole category: `holistic`, `research`, `conventional` or `contested`. Allowing one website overrides a blocked category for just that site.

## 3. Download the holistic sites, once

```
momllm crawl
```

This copies articles from the holistic websites onto this PC, so searching them never leaves the computer. It sends no search words, waits between requests, and follows each site's rules. The first run takes a while. Run it again monthly to pick up new articles, and later runs only fetch what changed.

After that, `ask`, `interpret` and `protocol` all search the local copy automatically, with no approval prompts, because nothing goes out.

## 4. Quick search of the live web

```
momllm fp "berberine insulin resistance"
momllm fp "MCAS mast cell"
```

A search takes about a minute and a half, because it asks every source and reads each holistic site's articles. Wikipedia shows as refused for now, and web search shows as needing a key. Both are expected.

It shows the exact words before anything leaves the computer. Type `y` to send or `n` to cancel. Results are saved to the shelves, with each site's name and label.

Try typing a patient detail, such as `momllm fp "my client ferritin 18"`, and watch it refuse.

## 5. Ask a question

```
momllm ask "How might berberine help insulin resistance, and what should I watch for?"
```

Answers cite sources with their labels. If nothing on the shelves covers the question, it says so and gives a labeled general answer.

## 6. Build a protocol

```
momllm protocol "insulin resistance"
```

1. Approve each of the six searches with `y`.
2. It writes the article. This takes a few minutes, because the writer model is the larger Qwen3.5 9B.
3. Read the article. Open the HTML file path it prints for an easier read.
4. It asks whether to save it to your library. `n` keeps it as a draft.

To disagree with a draft, then research alternatives and rewrite:

```
momllm disagree insulin-resistance "Too focused on drugs. Look at herbs and diet." --section "Herbs and supplements"
```

Then:

```
momllm protocols                         the library and drafts
momllm protocols insulin-resistance      read one, and save it if it's a draft
momllm refresh                           re-research anything older than a month
```

## 7. Labs

```
momllm labs --text "FAKE: Fasting insulin 19 uIU/mL (2-20); Fasting glucose 104 mg/dL (70-99); HbA1c 5.9 % (4.0-5.6)" --context "Tired after meals"
```

Check the values it found, then:

```
momllm labs-ok <lab-id>
momllm interpret <lab-id>
```

## 8. Teach it

```
momllm correct "Always pair berberine with food, and start low." --topic "berberine"
momllm memory
momllm forget <id>
```

Ask the berberine question again and watch the answer change.

## Web search across the whole internet

This is optional. The holistic websites, Wikipedia and research databases all work without it.

There's no free, keyless whole-web search engine left, so this needs an account with one engine. Tavily has a free tier of 1,000 searches a month with no card. Brave and Marginalia work too.

1. Sign up at the engine's website and copy your key.
2. Create `C:\MomLLM\dev-data\secrets\search-keys.toml` with one line, such as:

```
tavily = "your-key-here"
```

3. Restart the backend window.

Only the search words go to the engine. Pages are only read from websites your settings allow, and only where the site permits automated access.
