# Discord Recap Bot

A Discord bot that counts what people say and turns it into a Spotify Wrapped-style card: top words, a personality title, streaks, and a **signature word**, the one you say far more than anyone else in the server.

![A recap card showing top words, a signature word, and stats](docs/recap.png)

The people and numbers in these pictures are made up.

## Commands

| Command | What it does |
|---|---|
| `/recap [member] [period]` | A card with someone's top words and stats |
| `/topwords [member] [period]` | A longer list, top 20 |
| `/leaderboard stats [rank_by] [period]` | Most messages, most words, or longest streak |
| `/leaderboard word <word> [period]` | Who says a word the most |
| `/serverrecap [period]` | A card for the whole server |
| `/privacy info`, `optout`, `optin`, `delete` | See what's stored about you, stop tracking, or erase it |

Periods are the last 7 days, 30 days, 365 days, or all time.

These need the Manage Server permission:

| Command | What it does |
|---|---|
| `/config timezone` | Sets the timezone for busiest hours, streaks, and recaps |
| `/config recaps` | Posts a server recap every Monday or on the 1st of the month, around 9 AM |
| `/config ignore`, `unignore` | Skips a channel or a whole category |
| `/config hideword`, `unhideword` | Keeps a word off cards and leaderboards |
| `/config show` | Shows the current settings |
| `/import start`, `status`, `stop` | Counts messages from before the bot joined |

## Setup

You need [Python](https://www.python.org/downloads/) 3.11 or newer.

### 1. Make the bot on Discord

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
2. Open the **Bot** page. Under **Privileged Gateway Intents**, turn on **Message Content Intent** and save. Without it the bot can't read words.
3. On the same page, click **Reset Token** and copy the token.

The token is the password to your bot. Don't post it, send it to anyone, or commit it. If it ever gets out, click **Reset Token** again and the old one stops working.

### 2. Invite it to your server

Copy the **Application ID** from the **General Information** page, put it in this link in place of `YOUR_APP_ID`, and open the link:

```
https://discord.com/oauth2/authorize?client_id=YOUR_APP_ID&scope=bot+applications.commands&permissions=117760
```

That asks for View Channels, Send Messages, Embed Links, Attach Files, and Read Message History. Don't give the bot Administrator. Without it, the bot can't see private channels unless you add it to them, so private chats stay out of the stats.

### 3. Run it

On Mac or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows:

```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Open `.env`, paste your token after `DISCORD_TOKEN=`, and start the bot:

```
python -m recapbot
```

You should see "Logged in as" with your bot's name. If the slash commands don't show up, restart Discord.

### 4. Set up your server

Do these in order, because changes only affect messages counted afterward:

1. `/config timezone`
2. `/config ignore` for any channels you want left out
3. `/import start`

### 5. Check that it works

- [ ] Send a few messages, then run `/recap` and `/topwords`.
- [ ] Run `/import start`, wait for `/import status` to say it's finished, and note your message count in `/recap period:all time`. Import again. The count should only go up by messages you sent since.
- [ ] Stop the bot, send a message, and start the bot. Within a minute or two that message should be counted.
- [ ] Have a friend without Manage Server look for `/config`. They shouldn't see it.
- [ ] Try `/privacy delete`, then `/recap`. It should say you're opted out.

## Keeping it online

The bot only works while the program is running. Your own computer is fine for testing. To keep it on all day, use a spare laptop, a Raspberry Pi, or a small paid server. If it goes offline for a while, it counts what it missed when it comes back.

All the stats are in `recap.db`. To back it up, stop the bot and copy that file.

## Privacy

- Message text is never saved. The bot counts the words, then throws the text away.
- It stores counts of messages and words for each person, by day and hour, plus the IDs of counted messages so nothing is counted twice.
- Anyone can opt out or erase their stats with `/privacy`.
- Removing the bot from a server deletes that server's stats, except the list of who opted out. The bot has to be running when you remove it.

Tell people in your server that the bot is there and what it counts. Before you let servers beyond your friends use it, read Discord's [Developer Policy](https://support-dev.discord.com/hc/en-us/articles/8563934450327-Discord-Developer-Policy). Once 10,000 people can see the bot, Discord also makes you [apply](https://docs.discord.com/developers/gateway/getting-started-with-privileged-intent-review) to keep reading messages.

## Things it doesn't do

- Editing or deleting a message doesn't change its counts.
- Import covers channels and active threads, not archived threads.
- Languages written without spaces between words, like Chinese and Japanese, don't split into words properly. Cards can show Latin, Greek, and Cyrillic letters, and skip words in other alphabets.

## Changing things

| To change | Edit |
|---|---|
| How cards look | `recapbot/cards.py` |
| Personality titles | `recapbot/titles.py` |
| Filler words that get skipped | `recapbot/data/stopwords.txt` |
| Words that never show up | `recapbot/data/hidden_words.txt` |

To see your card changes without Discord, run `python -m recapbot.demo` and look in the `demo_cards` folder.

To run the tests:

```
pip install -r requirements-dev.txt
pytest
```

## Ideas for later

1. Voice and emoji stats: voice time, favorite emojis, who you reply to most
2. `/versus`: two people's stats on one card
3. A click-through story with several cards, like real Wrapped
4. A special year in review every December
5. Badges or roles for things like a 30 day streak
6. Word of the day: the bot secretly picks a word, and the first person to say it wins
7. An opt-in AI roast or hype line written only from your stats, never your messages

## Credits

Fonts are [Poppins](https://github.com/itfoundry/Poppins) and [Noto Sans](https://github.com/notofonts/latin-greek-cyrillic), both under the SIL Open Font License (see `recapbot/assets/fonts`). The hidden words list is based on [LDNOOBW](https://github.com/LDNOOBW/List-of-Dirty-Naughty-Obscene-and-Otherwise-Bad-Words), CC BY 4.0.
