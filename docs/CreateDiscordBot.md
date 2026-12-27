# Create an application in Discord


[<< Back](../README.md)


1. Sign in to your Discord account

2. Go to [Discord Developer Portal](https://discord.com/developers/applications)

![Discord Developer Portal](../media/01-create-application.png)

   1. Click on `New Application` to create a new application
   2. Enter the name of the application and click on `Create`

3. Enable Bot
   1. Go to the OAuth2 tab and scroll down to the `OAuth2 URL Generator` section and select `bot` in the `scopes` section;
   2. Select the permissions you want to give to the bot and copy the URL generated

![OAuth2 URL Generator](../media/02-enable-bot-and-permissions.png)
    3. This will generate a URL that you can use to invite the bot to your server

4. Get the bot token
    1. Go to the `Bot` tab and click on `Reset` to generate a new token
    2. Click on `Yes, do it!` to confirm
    3. Click on `Copy` to copy the bot token

![Bot Token](../media/03-get-bot-token.png)


5. Enable Privileged Gateway Intents
   1. Go to the `Bot` tab and scroll down to the `Privileged Gateway Intents` section
   2. Enable the `PRESENCE INTENT`, `SERVER MEMBERS INTENT` and `MESSAGE CONTENT INTENT` options
   3. Click on `Save Changes` to save the changes

![Privileged Gateway Intents](../media/04-enable-privileged-gateway-intents.png)


6. Add the bot to your server
   1. Open the URL generated in the previous step
   2. Select the server you want to add the bot to and click on `Continue`
   3. Click on `Authorize` to add the bot to the server

![Add Bot to Server](../media/05-add-bot-to-server.png)



## Two-factor authentication of the bot owner

If the server requires 2FA for moderation (`Server Settings` → `Safety Setup`), the Discord account that
**owns the bot application** (for a team application, check the team owner) must have 2FA active. Without it
the bot's moderation actions, such as `/add-role`, fail even with the right permissions and role order. We
saw it as `50001 (Missing Access)`.

1. Sign in to Discord with the account that owns the application
2. Go to `User Settings` → `Account` → `Multi-Factor Authentication` and click on `Set up`
3. Save the recovery codes where the team can reach them, never in the repository or in Discord

`/bot-permissions-diagnostic` cannot check the owner's 2FA, so it can report that the bot is able to assign
a role while this is still missing.

## Update Bot Permissions

   1. Go to the `OAuth2`;
   2. Select `bot` in the `scopes` section;
   3. Select the permissions you want to give to the bot and copy the URL generated

## Permissions

* `Manage Roles`;
* `Manage Channels`;

* `Manage Events`;
* `Create Events`;

* `Send Messages`;
* `Mention Everyone`;

* `Manage Messages`;

* `Embed Links`;
* `Attach Files`;

-> Permissions Integer: `17601044604944`

> https://discord.com/oauth2/authorize?client_id=<client_id>&permissions=<permissions_integer>&integration_type=0&scope=bot
