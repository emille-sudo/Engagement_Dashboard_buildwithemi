# Engagement Dashboard for @buildwithemi

An auto-updating, interactive dashboard turning audience engagement data into practical posting recommendations.

**[Click here to view](https://emille-sudo.github.io/Engagement_Dashboard_buildwithemi/)**

It answers three questions:

- **When should I post?** performance by the hour a reel was published.
- **How long should my videos be?** performance by video duration.
- **How often should I post?** performance by how many hours passed since the previous reel.

## Features

- **Six engagement metrics:** switch between views, likes, follows, shares, comments and saves. 
- **Recommendations:** the best performing posting time, video length/posting gap, compared with account's average.
- **Outlier toggle:** uses 1.5× IQR rule to hide viral outliers; a single breakout reel won't skew the averages.
- **Hover details:** see the exact average and how many reels sit behind every point.

## How it works

1. `fetch.py` pulls reel data and insights from the official Instagram Graph API, and reads each video's length from its file header.
2. A gitHub action runs it every hour and publishes the fresh numbers, together with `dashboard.html`, to gitHub pages.
3. The open dashboard checks for new data every 5 minutes, so it stays live without reloading.
