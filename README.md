# Engagement Dashboard · @buildwithemi

An interactive dashboard that turns Instagram Reel data into clear, practical posting recommendations, and keeps itself up to date.

**[Open the live dashboard →](https://emille-sudo.github.io/Engagement_Dashboard_buildwithemi/)**

It answers three questions every creator asks:

- **When should I post?** Performance by the hour a reel was published.
- **How long should my videos be?** Performance by video duration.
- **How often should I post?** Performance by how many hours passed since the previous reel, to show whether posting back-to-back helps or hurts.

## What it offers

- **Six engagement metrics:** Views, Likes, Follows, Shares, Comments and Saves. Switch between them with one click.
- **Three lenses:** compare any metric against time of day, video duration, or the gap between reels.
- **Recommendations:** the best-performing posting time, video length and posting gap, each compared with the account's average and flagged when it's based on only a few reels.
- **Outlier toggle:** hide viral one-offs (using the standard 1.5× IQR rule) so a single breakout reel doesn't skew the averages.
- **Hover details:** see the exact average and how many reels sit behind every point.
- **Always current:** data refreshes hourly in the background, and the open dashboard picks up new numbers automatically.
- **Table view:** the numbers behind every chart, for accessibility and quick reference.
- **Light and dark mode:** follows your system setting.

## How it works

1. `fetch.py` pulls reel data and insights from the official Instagram Graph API, and reads each video's length from its file header.
2. A GitHub Action runs it every hour and publishes the fresh numbers, together with `dashboard.html`, to GitHub Pages. There's no server and no database.
3. The open dashboard checks for new data every 5 minutes, so it stays live without reloading.

It can also run entirely on a Mac: `fetch.py` saves the data locally, and `schedule.sh` refreshes it hourly.

Built with plain HTML, CSS and JavaScript, plus the Python standard library: no frameworks or dependencies.

## Privacy

The access token is stored as an encrypted GitHub secret and is never committed to this repository; the fetched data is published only to the live page, not to the repository (see `.gitignore`). `.env.example` shows which settings are needed, without any real values.
