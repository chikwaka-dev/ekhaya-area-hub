# eKhaya Area Hub

News headlines, research and weather for **Mutoko** and **Goromonzi** (and any town you add), in one installable app that keeps working offline.

## How it stays up to date
1. **Every hour, on GitHub's computers (free):** a scheduled job collects the latest headlines (Google News), research (OpenAlex) and the 7-day forecast (Open-Meteo) for each area in `areas.json`, and saves them in the `data` folder of your app's website. Because the app reads these files from its own website, phone browsers do not block it, and no third-party news service limits it.
2. **While the app is open:** it checks for new items every 30 minutes (change this in ⚙ Settings: 15 min, 30 min, 1 hour, 3 hours or off). It also checks when you open it and when the phone comes back online. New items get a yellow **NEW** mark and a number on the tab.
3. **Backup route:** if the hourly files are missing or more than 2 hours old, the app asks the weather and research services directly, and gets headlines through the free rss2json service.
4. **Offline:** everything last loaded stays on the phone: headlines, research list, forecast and your saved items.

## Put it online (free, about 15 minutes)
1. Sign in at github.com and make a new **public** repository, for example `area-hub`.
2. Upload everything in this folder, **including the hidden `.github` folder** (on a computer, drag the whole folder in; if `.github` is skipped, use "Add file > Create new file", name it `.github/workflows/update-data.yml` and paste in that file's text).
3. Open **Settings > Pages**. Under "Build and deployment", set **Source** to **GitHub Actions**. (This is different from the old Mutoko Hub, which used "Deploy from a branch".)
4. Open the **Actions** tab. If GitHub asks, press the button to enable workflows. Choose **Update area data and publish** and press **Run workflow**.
5. After about 2 minutes the app is live at `https://YOUR-USERNAME.github.io/area-hub/`. On a phone, open the link and choose **Add to Home screen** (or **Install app**).

After that, the job runs by itself every hour. GitHub sometimes runs it a little late.

## Using the app
- **Area chips** at the top: tap to show or hide Mutoko, Goromonzi, Murewa and Marondera. **+ Add area** finds any town or ward and starts collecting for it on that phone.
- **Today:** weather for each area, warnings (heavy rain, strong wind, heat), the latest headlines and research, and quick links to videos, Facebook, Google Scholar, photos and the map.
- **Weather:** tap a bar in the rain chart to see that hour; tap a day to see it hour by hour. Each area has a **farming calendar**: whether the coming rain is enough to plant, the best spraying hours for the next three days (calm wind, no rain for six hours after) and heavy-rain warnings. Its sources are listed under it.
- **News:** search, filter by area or newspaper, or show only new headlines.
- **Area:** a profile of each area (history, wards, chiefs, schools, missions, clinics, economy) with a numbered source on every fact; **Schools & clinics** from OpenStreetMap with a map link for each; **Opportunities** (jobs, tenders, investment news) and **Health alerts** (local and national) updated every hour; **Emergency** numbers (police, ambulance, fire, 112, ZESA faults) that you tap to call, with sources, plus the area's hospitals. Recent health alerts also show on Today.
- **Markets:** the ZiG to US dollar rate (updated every hour), GMB grain prices, the tobacco season average, and the latest maize, tobacco, cattle and currency price news. Fixed prices are dated and sourced; edit `reference.json` when new prices are announced.
- **WhatsApp:** every headline, opportunity and health alert has a WhatsApp button that sends it to a chat or group.
- **ChiShona:** ⚙ Settings → Language. Buttons, headings, weather and the farming calendar switch to ChiShona; news and area profiles stay as published.
- **Research:** filter by topic, sort by newest or most cited, show only papers that are free to read, or search any topic online (for example "Chikwaka history").
- **Saved:** keep headlines and papers, search them, and share the whole list on WhatsApp.
- **⟳** updates now. **⚙ Data saver** uses only the small hourly files, to save airtime.

## Change or add areas for everyone
Edit `areas.json` on GitHub (the map point, the search words for news, and the research topics). The hourly job and every phone pick up the change on the next update.

## Things to know
- eKhaya Area Hub is an independent community page. It is not an official council, government or traditional authority site, and it carries no council logos or crests.
- Area profiles live in `areas.json` under `profile`. Add a fact only with a public source, and add the source to that area's `sources` list. Headmen and village heads are left as "Not listed yet" until a public source names them.
- Schools and clinics come from OpenStreetMap (© OpenStreetMap contributors, ODbL) and refresh once a week. Places whose names match `HIDE_PLACES` in `scripts/update_data.py` are never shown.
- Health alerts are news headlines, not medical advice.
- Headlines link to the original newspapers. The app never copies whole articles.
- Weather comes from Open-Meteo, which is free for non-commercial use (CC BY 4.0). Research comes from OpenAlex. Google News feeds are for personal, non-commercial use. Do not sell this app.
- Google sometimes refuses automated requests. When that happens the job keeps the headlines it already has and tries again the next hour.
- GitHub turns off scheduled jobs in a public repository after 60 days with no activity. The job saves new data each hour, which should count as activity, but if updates ever stop, open **Actions**, choose the workflow and press **Enable workflow**.
- Background updates while the app is closed work only on some phones (Chrome on Android, app installed). Otherwise it updates the moment you open it.
