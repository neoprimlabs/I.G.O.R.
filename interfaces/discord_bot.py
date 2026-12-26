import io
import logging
import re

import discord

import config
from agents import monitor
from orchestrator import Orchestrator
from sanitize import clean as _sanitize

logger = logging.getLogger(__name__)


def _filename_from_response(content: str) -> str:
    first_line = content.split("\n")[0].strip()
    if first_line.startswith("#"):
        title = first_line.lstrip("#").strip()
        slug = re.sub(r"[^\w\s-]", "", title.lower())
        slug = re.sub(r"[\s_]+", "-", slug).strip("-")[:60]
        return f"{slug}.md" if slug else "response.md"
    return "response.md"


class IgorBot(discord.Client):
    """Discord interface for I.G.O.R. - Phase 1.

    Accepts DMs only. All messages pass through the orchestrator's security
    check before any processing occurs. Unauthorized user IDs are silently
    dropped - no response, no acknowledgment.

    Note: message_content is a privileged intent and must also be enabled in
    the Discord Developer Portal under Bot > Privileged Gateway Intents.
    """

    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self._orchestrator: Orchestrator | None = None
        self._dm_channel: discord.DMChannel | None = None

    async def on_ready(self) -> None:
        logger.info("I.G.O.R. online: %s (ID: %d)", self.user, self.user.id)
        # Fresh orchestrator on every connection - resets session context per spec
        self._orchestrator = Orchestrator(notify=self.send_to_user, notify_file=self.send_file_to_user)
        monitor.setup(send_fn=self.send_to_user, send_file_fn=self.send_file_to_user,
                      connected_fn=lambda: monitor.gateway_connected(self))
        import approvals
        approvals.set_sender(self.send_to_user)
        import clarify
        clarify.set_sender(self.send_to_user)
        import deliver
        deliver.set_sender(self.send_bytes_to_user)
        import background
        lost = background.lost_in_restart()
        if lost:
            await self.send_to_user(lost)
        import hooks
        hooks.set_sender(self.send_to_user)
        hooks.fire_startup()
        import http_server
        await http_server.start(lambda: self._orchestrator, self.send_to_user)

    async def on_message(self, message: discord.Message) -> None:
        if self.user is None or message.author.id == self.user.id:
            return
        if not isinstance(message.channel, discord.DMChannel):
            return
        if self._orchestrator is None:
            return

        # Cache the DM channel for proactive messages (monitor digests, rate limit notices)
        self._dm_channel = message.channel

        content, prefer_tools, attached = message.content, False, None
        # Only the authorised user's attachments are read: each one costs an API call,
        # and anyone else's message is dropped by the orchestrator anyway.
        if message.attachments and message.author.id == config.AUTHORIZED_USER_ID:
            import saved
            from agents import inbound
            try:
                async with message.channel.typing():
                    await saved.hold(message.attachments)
                    attached = (message.content, [])
                    parts, prefer_tools = await inbound.read(message.attachments, ask=content)
                attached = (message.content, parts)
                content = inbound.combine(content, parts)
            except Exception as e:
                logger.error("Reading attachments failed - %s: %s", type(e).__name__, e)

        try:
            result = await self._orchestrator.process(message.author.id, content, prefer_tools=prefer_tools,
                                                      attached=attached)
        except Exception as e:
            logger.error("Unhandled error in message processing - %s: %s", type(e).__name__, e)
            return

        if result is not None:
            response, as_file = result
            response = _sanitize(response)
            try:
                if as_file:
                    await message.channel.send(
                        file=discord.File(io.BytesIO(response.encode("utf-8-sig")), filename=_filename_from_response(response))
                    )
                else:
                    await self._send_chunked(message.channel, response)
            except Exception as e:
                logger.error("Failed to send response - %s: %s", type(e).__name__, e)
                return
            await self._follow_through(message.channel)

    async def _follow_through(self, channel: discord.abc.Messageable) -> None:
        """More rounds on a React reply that stopped short, typing while each runs."""
        async def send(text: str) -> None:
            await self._send_chunked(channel, _sanitize(text))
        try:
            await self._orchestrator.follow_through(send, typing=channel.typing)
        except Exception as e:
            logger.error("Follow-through failed - %s: %s", type(e).__name__, e)

    async def _send_chunked(self, channel: discord.abc.Messageable, content: str) -> None:
        limit = 2000
        if len(content) <= limit:
            await channel.send(content, suppress_embeds=True)
            return
        lines = []
        for line in content.split("\n"):
            while len(line) > limit:
                lines.append(line[:limit])
                line = line[limit:]
            lines.append(line)
        chunk = ""
        for line in lines:
            candidate = chunk + ("\n" if chunk else "") + line
            if len(candidate) > limit:
                if chunk:
                    await channel.send(chunk, suppress_embeds=True)
                chunk = line
            else:
                chunk = candidate
        if chunk:
            await channel.send(chunk, suppress_embeds=True)

    async def _get_dm_channel(self) -> discord.DMChannel | None:
        if self._dm_channel is not None:
            return self._dm_channel
        try:
            user = await self.fetch_user(config.AUTHORIZED_USER_ID)
            self._dm_channel = await user.create_dm()
            return self._dm_channel
        except Exception as e:
            logger.error("Failed to get DM channel - %s: %s", type(e).__name__, e)
            return None

    async def send_to_user(self, content: str) -> bool:
        """Proactive send: digests, alerts, notifications, send_message.

        Replies to the user go through _send_chunked in on_message and are recorded
        by _update_context. Everything that arrives here was unprompted, so it is
        recorded separately - otherwise IGOR has no memory of anything it says on
        its own initiative.

        Returns whether it was delivered. Scheduled messages delete an entry only
        on True; every other caller ignores it.
        """
        content = _sanitize(content)
        for attempt in range(2):
            channel = await self._get_dm_channel()
            if channel is None:
                return False
            try:
                await self._send_chunked(channel, content)
                if self._orchestrator is not None:
                    self._orchestrator.record_outbound(content)
                return True
            except discord.HTTPException:
                self._dm_channel = None
        logger.error("Failed to send message to user after retry")
        return False

    async def send_bytes_to_user(self, data: bytes, filename: str) -> bool:
        """A real file, from deliver.py. Not recorded as a post: the reply that goes with it is."""
        for attempt in range(2):
            channel = await self._get_dm_channel()
            if channel is None:
                return False
            try:
                await channel.send(file=discord.File(io.BytesIO(data), filename=filename))
                return True
            except discord.HTTPException as e:
                logger.error("Failed to send %s - %s: %s", filename, type(e).__name__, e)
                self._dm_channel = None
        return False

    async def send_file_to_user(self, content: str) -> None:
        content = _sanitize(content)
        for attempt in range(2):
            channel = await self._get_dm_channel()
            if channel is None:
                return
            try:
                filename = _filename_from_response(content)
                await channel.send(file=discord.File(io.BytesIO(content.encode("utf-8-sig")), filename=filename))
                if self._orchestrator is not None:
                    # The file itself can be large; record that it was sent and enough
                    # of it to answer "what did you send me", not the whole thing.
                    self._orchestrator.record_outbound(
                        "Sent as file attachment ({}):\n{}".format(filename, content[:3000])
                    )
                return
            except discord.HTTPException:
                self._dm_channel = None
            except Exception as e:
                logger.error("Failed to send file to user - %s: %s", type(e).__name__, e)
                return
        logger.error("Failed to send file to user after retry")


async def run_bot() -> None:
    bot = IgorBot()
    await bot.start(config.DISCORD_BOT_TOKEN)
