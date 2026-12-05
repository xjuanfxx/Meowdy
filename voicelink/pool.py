"""MIT License

Copyright (c) 2023 - present Vocard Development

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

from __future__ import annotations

import asyncio
import os
import time
import re
import aiohttp
import logging

from discord import Client, Member
from discord.ext.commands import Bot
from typing import Dict, Optional, Union, List, Any, TYPE_CHECKING
from urllib.parse import quote

from . import (
    __version__
)

from .enums import SearchType, NodeAlgorithm
from .exceptions import (
    NodeConnectionFailure,
    NodeCreationError,
    NodeException,
    NodeNotAvailable,
    NoNodesAvailable,
    TrackLoadError
)
from .objects import Playlist, Track
from .utils import ExponentialBackoff, NodeStats, NodeInfo, Ping
from .enums import RequestMethod
from .ratelimit import YTRatelimit, YTToken, STRATEGY
from .config import Config

if TYPE_CHECKING:
    from .player import Player

URL_REGEX = re.compile(
    r"https?://(?:www\.)?.+"
)

NODE_VERSION = "v4"

# Failover settings
CONNECT_TIMEOUT = 15      # seconds to wait for a node before giving up on one attempt
MAX_RECONNECT_DELAY = 60  # never wait more than this between reconnection attempts
REQUEST_TIMEOUT = 10      # seconds before a REST request to a node is given up (free nodes can hang)
LOAD_TIMEOUT = 15         # same, for searches and playlist loads
HEDGE_DELAY = 2.5         # a search that takes longer than this is also sent to the next best node
ERROR_PENALTY_TIME = 300  # a node that failed a search is tried last for this many seconds

class Node:
    """The base class for a node. 
       This node object represents a Lavalink node.
    """

    def __init__(
        self,
        *,
        pool,
        bot: Bot,
        host: str,
        port: int,
        password: str,
        identifier: str,
        secure: bool = False,
        heartbeat: int = 30,
        yt_ratelimit: dict = None,
        session: Optional[aiohttp.ClientSession] = None,
        resume_key: Optional[str] = None,
        logger: Optional[logging.Logger] = None
    ):
        self._bot: Bot = bot
        self._host: str = host
        self._port: int = port
        self._pool: NodePool = pool
        self._password: str = password
        self._identifier: str = identifier
        self._heartbeat: int = heartbeat
        self._secure: bool = secure
        self._logger: Optional[logging.Logger] = logger
        self._stats: Optional[NodeStats] = None

        self._websocket_uri: str = f"{'wss' if self._secure else 'ws'}://{self._host}:{self._port}/" + NODE_VERSION + "/websocket"
        self._rest_uri: str = f"{'https' if self._secure else 'http'}://{self._host}:{self._port}"

        self._session: aiohttp.ClientSession = session or aiohttp.ClientSession()
        self._websocket: aiohttp.ClientWebSocketResponse = None
        self._task: asyncio.Task = None

        self.resume_key: str = resume_key or str(os.urandom(8).hex())
        self._session_id: str = None
        self._available: bool = None
        self._rest_latency: Optional[float] = None    # seconds, moving average of searches
        self._last_search_error: Optional[float] = None

        self._headers: Dict[str, str] = {
            "Authorization": self._password,
            "User-Id": str(bot.user.id),
            "Client-Name": f"Voicelink/{__version__}",
            'Resume-Key': self.resume_key
        }

        self._players: Dict[int, Player] = {}
        self._info: Optional[NodeInfo] = None
        
        self.yt_ratelimit: Optional[YTRatelimit] = STRATEGY.get(yt_ratelimit.get("strategy"))(self, yt_ratelimit) if yt_ratelimit and yt_ratelimit.get("tokens") else None

        self._bot.add_listener(self._update_handler, "on_socket_response")

    def __repr__(self):
        return (
            f"<Voicelink.node ws_uri={self._websocket_uri} rest_uri={self._rest_uri} "
            f"player_count={len(self._players)}>"
        )
    
    def get_player(self, guild_id: int) -> Optional[Player]:
        """Takes a guild ID as a parameter. Returns a voicelink Player object."""
        return self._players.get(guild_id, None)
    
    @property
    def is_connected(self) -> bool:
        """"Property which returns whether this node is connected or not"""
        return self._websocket is not None and not self._websocket.closed


    @property
    def stats(self) -> NodeStats:
        """Property which returns the node stats."""
        return self._stats

    @property
    def players(self) -> Dict[int, Player]:
        """Property which returns a dict containing the guild ID and the player object."""
        return self._players

    @property
    def bot(self) -> Bot:
        """Property which returns the discord.py client linked to this node"""
        return self._bot

    @property
    def player_count(self) -> int:
        """Property which returns how many players are connected to this node"""
        return len(self.players)

    @property
    def pool(self) -> NodePool:
        """Property which returns the pool this node is apart of"""
        return self._pool

    @property
    def latency(self) -> float:
        """Property which returns the latency of the node"""
        return Ping(self._host, port=self._port).get_ping()

    async def _update_handler(self, data: dict) -> None:
        await self._bot.wait_until_ready()

        if not data:
            return

        if data["t"] == "VOICE_SERVER_UPDATE":
            guild_id = int(data["d"]["guild_id"])
            try:
                player = self._players[guild_id]
                await player.on_voice_server_update(data["d"])
            except KeyError:
                return

        elif data["t"] == "VOICE_STATE_UPDATE":
            if int(data["d"]["user_id"]) != self._bot.user.id:
                return

            guild_id = int(data["d"]["guild_id"])
            try:
                player = self._players[guild_id]
                await player.on_voice_state_update(data["d"])
            except KeyError:
                return
            
    async def _listen(self) -> None:
        backoff = ExponentialBackoff(base=7)

        while True:
            try:
                msg = await self._websocket.receive()

                if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.CLOSED):
                    self._available = False
                    self._logger.warning(f"WebSocket closed for node [{self._identifier}]")
                    break

                elif msg.type == aiohttp.WSMsgType.ERROR:
                    self._logger.error(f"WebSocket error for node [{self._identifier}]")
                    break
                
                self._bot.loop.create_task(self._handle_payload(msg.json()))

            except aiohttp.ClientConnectionError as e:
                self._logger.error(f"Connection error: {e}")
                self._available = False
                break
            
            except Exception as e:
                self._logger.exception(f"Unexpected error: {e}")
                self._available = False
                break

        self._available = False
        if self._players:
            await self._move_players()

        await self._reconnect_loop()

    async def _move_players(self) -> None:
        """Moves every player of this (dead) node to another available node,
           so the music keeps playing instead of waiting for this node to come back.
           If there is no other node, the players stay here and get restored on reconnect."""
        for player in list(self._players.values()):
            try:
                new_node = self._pool.get_node(exclude=self)
            except NoNodesAvailable:
                self._logger.warning(
                    f"Node [{self._identifier}] is down and there is no other node available. "
                    f"{len(self._players)} player(s) will wait for it to come back."
                )
                return

            try:
                self._logger.info(f"Moving player {player.guild.id} from node [{self._identifier}] to [{new_node._identifier}]")
                await player.change_node(node=new_node)
            except Exception as e:
                self._logger.error(f"Failed to move player {player.guild.id} to node [{new_node._identifier}]: {e}")

    async def _reconnect_loop(self) -> None:
        """Keeps trying to reconnect this node in the background, forever."""
        backoff = ExponentialBackoff(base=7)
        while not self._available:
            retry = min(backoff.delay(), MAX_RECONNECT_DELAY)
            self._logger.info(f"Trying to reconnect node [{self._identifier}] in {round(retry)}s")
            await asyncio.sleep(retry)
            try:
                await self.connect()
            except Exception as e:
                self._logger.error(f"Reconnection failed for node [{self._identifier}]: {e}")

    async def _handle_payload(self, data: dict) -> None:
        op = data.get("op", None)
        if not op:
            return

        if op == "ready":
            self._session_id = data.get("sessionId")

        if op == "stats":
            self._stats = NodeStats(data)
            return

        if op not in ("event", "playerUpdate"):
            return

        # Events without a guild (or for a guild we don't play in) are ignored.
        # Some Lavalink-compatible servers send node-level events without guildId.
        guild_id = data.get("guildId")
        player = self._players.get(int(guild_id)) if guild_id else None
        if not player:
            return

        if op == "event":
            await player._dispatch_event(data)
        elif op == "playerUpdate":
            await player._update_state(data)

    async def send(self, method: RequestMethod, query: str, data: Union[dict, str] = {}, timeout: float = REQUEST_TIMEOUT) -> dict:
        if not self._available:
            raise NodeNotAvailable(f"The node '{self._identifier}' is unavailable.")
        
        uri: str = f"{self._rest_uri}/{NODE_VERSION}/{query}"
        async with self._session.request(
            method=method.value,
            url=uri,
            headers={"Authorization": self._password},
            json=data,
            timeout=aiohttp.ClientTimeout(total=timeout)
        ) as resp:
            if resp.status >= 300:
                detail = ""
                try:
                    body = await resp.json(content_type=None)
                    detail = (body or {}).get("message") or (body or {}).get("error") or ""
                except Exception:
                    pass
                raise NodeException(
                    f"Node [{self._identifier}] answered {resp.status} to {method.value.upper()} {query.split('?')[0]}"
                    + (f": {detail}" if detail else "")
                )
            
            if method == RequestMethod.DELETE:
                return await resp.json(content_type=None)

            return await resp.json()

    async def connect(self) -> Node:
        """Initiates a connection with a Lavalink node and adds it to the node pool."""

        try:
            if self._available:
                self._logger.info(f"Node [{self._identifier}] already connected.")
                return
            
            self._websocket = await asyncio.wait_for(
                self._session.ws_connect(
                    self._websocket_uri, headers=self._headers, heartbeat=self._heartbeat
                ),
                timeout=CONNECT_TIMEOUT
            )

            self._task = self._bot.loop.create_task(self._listen())
            self._available = True
            self._info = NodeInfo(await self.send(RequestMethod.GET, query="info"))
            
            self._logger.info(f"Node [{self._identifier}] is connected!")
        
        except aiohttp.ClientConnectorError:
            raise NodeConnectionFailure(
                f"The connection to node '{self._identifier}' failed."
            )
        except aiohttp.WSServerHandshakeError:
            raise NodeConnectionFailure(
                f"The password for node '{self._identifier}' is invalid."
            )
        except aiohttp.InvalidURL:
            raise NodeConnectionFailure(
                f"The URI for node '{self._identifier}' is invalid."
            )
        except Exception as e:
            # Timeouts, network errors or an unexpected answer (e.g. a Lavalink-compatible server
            # with a slightly different /info): leave the node cleanly offline so it is retried.
            self._available = False
            if self._websocket and not self._websocket.closed:
                await self._websocket.close()
            raise NodeConnectionFailure(
                f"The connection to node '{self._identifier}' failed. ({type(e).__name__})"
            )
        
        if self.players:
            await self.reconnect()

        return self
              
    async def disconnect(self, remove_from_pool: bool = False) -> None:
        """Disconnects a connected Lavalink node and removes it from the node pool.
           This also destroys any players connected to the node.
        """
        for player in self.players.copy().values():
            await player.teardown()
        
        await self._websocket.close()
        if remove_from_pool:
            del self._pool._nodes[self._identifier]
        self._available = False
        self._task.cancel()
        
        self._logger.info(f"Node [{self._identifier}] is disconnected!")

    async def reconnect(self) -> None:
        await asyncio.sleep(10)
        for player in self.players.copy().values():
            await asyncio.sleep(3)
            try:
                if player._voice_state:
                    await player._dispatch_voice_update(player._voice_state)

                if player.current:
                    await player.play(track=player.current, start=min(player._last_position, player.current.length))

                    if player.is_paused:
                        await player.set_pause(True)
            except:
                await player.teardown()
            await asyncio.sleep(2)

    async def build_track(
        self,
        identifier: str,
        requester: Member = None
    ) -> Track:
        """
        Builds a track using a valid track identifier

        You can also pass in a discord.py Context object to get a
        Context object on the track it builds.
        """

        data = await self.send(RequestMethod.GET, f"decodetrack?encodedTrack={identifier}")
        return Track(track_id=identifier, info=data, requester=requester)

    async def get_tracks(
        self,
        query: str,
        *,
        requester: Member,
        search_type: SearchType = None
    ) -> Union[List[Track], Playlist]:
        """
        Fetches tracks, falling back to the other nodes when this one fails or finds nothing.

        Free Lavalink nodes often have a broken source (e.g. YouTube blocked on that host)
        while another node still works, so a search is only given up when every node
        has been tried. Raises the last error if every node failed with an error.
        """
        nodes = self._search_order()
        last_error: Optional[Exception] = None
        got_empty = False
        pending: Dict[asyncio.Task, Node] = {}
        next_index = 0

        def start_next() -> None:
            nonlocal next_index
            node = nodes[next_index]
            next_index += 1
            pending[asyncio.ensure_future(node._timed_load(query, requester=requester, search_type=search_type))] = node

        start_next()
        try:
            while pending:
                # Meowdy: if the best node is slow, ask the next one too and keep the first good answer
                can_hedge = next_index < len(nodes)
                done, _ = await asyncio.wait(pending.keys(), timeout=HEDGE_DELAY if can_hedge else None, return_when=asyncio.FIRST_COMPLETED)
                if not done:
                    start_next()
                    continue

                for task in done:
                    node = pending.pop(task)
                    try:
                        result = task.result()
                    except (TrackLoadError, NodeException, NodeNotAvailable, aiohttp.ClientError, asyncio.TimeoutError) as e:
                        last_error = e
                        self._logger.warning(f"Node [{node._identifier}] could not load '{query}': {e}")
                        continue

                    if result is None or (isinstance(result, list) and not result):
                        got_empty = True
                        continue

                    for track in (result.tracks if isinstance(result, Playlist) else result):
                        track.origin_node = node._identifier
                    if node is not self:
                        self._logger.info(f"Loaded '{query}' from fallback node [{node._identifier}]")
                    return result

                if not pending and next_index < len(nodes):
                    start_next()
        finally:
            for task in pending:
                task.cancel()

        if last_error and not got_empty:
            raise last_error
        return None

    def _search_score(self) -> float:
        """Lower is better: the node's recent response time, plus a penalty if it failed a search lately."""
        score = self._rest_latency if self._rest_latency is not None else 1.0
        if self._last_search_error and time.monotonic() - self._last_search_error < ERROR_PENALTY_TIME:
            score += 30
        return score

    def _search_order(self) -> List[Node]:
        """This node and every other available one, fastest and healthiest first (this node wins ties)."""
        others = [
            node for node in self._pool._nodes.values()
            if node is not self and node._available and node.is_connected
        ]
        return sorted([self] + others, key=lambda node: node._search_score() - (0.2 if node is self else 0))

    async def _timed_load(self, query: str, *, requester: Member, search_type: SearchType = None):
        """Loads tracks and remembers how fast and reliable this node was."""
        started = time.monotonic()
        try:
            result = await self._load_tracks(query, requester=requester, search_type=search_type)
        except asyncio.CancelledError:
            raise
        except Exception:
            self._last_search_error = time.monotonic()
            raise
        elapsed = time.monotonic() - started
        self._rest_latency = elapsed if self._rest_latency is None else self._rest_latency * 0.7 + elapsed * 0.3
        if result:
            self._last_search_error = None
        return result

    async def _load_tracks(
        self,
        query: str,
        *,
        requester: Member,
        search_type: SearchType = None
    ) -> Union[List[Track], Playlist]:
        """
        Fetches tracks from this node's REST api to parse into Lavalink.

        You can also pass in a discord.py Context object to get a
        Context object on any track you search.
        """
        if not search_type:
            search_type = Config().search_platform
            
        if not URL_REGEX.match(query) and ':' not in query:
            query = f"{search_type}:{query}"

        response: dict[str, Any] = await self.send(RequestMethod.GET, f"loadtracks?identifier={quote(query)}", timeout=LOAD_TIMEOUT)
        data = response.get("data")
        load_type = response.get("loadType")

        if not load_type:
            raise TrackLoadError("There was an error while trying to load this track.")
        
        elif load_type == "empty":
            return None

        elif load_type == "error":
            raise TrackLoadError(f"{data['message']} [{data['severity']}]")

        elif load_type in ("playlist", "recommendations"):
            return Playlist(playlist_info=data["info"], tracks=data["tracks"], requester=requester)

        elif load_type == "search":
            return [Track(track_id=track["encoded"], info=track["info"], requester=requester) for track in data]

        elif load_type == "track":
            return [Track(track_id=data["encoded"], info=data["info"], requester=requester)]
    
    async def update_refresh_yt_access_token(self, token: YTToken) -> dict:
        if not self._available:
            raise NodeNotAvailable(f"The node '{self._identifier}' is unavailable.")
        
        uri: str = f"{self._rest_uri}/youtube"
        async with self._session.request(
            method="POST",
            url=uri,
            headers={"Authorization": self._password},
            json={"refreshToken": token.token}
        ) as resp:
            if resp.status >= 300:
                raise NodeException(f"Getting errors from Lavalink REST api")

class NodePool:
    """The base class for the node pool.
       This holds all the nodes that are to be used by the bot.
    """

    _nodes: Dict[str, Node] = {}

    def __repr__(self):
        return f"<Voicelink.NodePool node_count={self.node_count}>"

    @property
    def nodes(self) -> Dict[str, Node]:
        """Property which returns a dict with the node identifier and the Node object."""
        return self._nodes

    @property
    def node_count(self) -> Optional[Node]:
        return len(self._nodes.values())
    
    @classmethod
    def get_best_node(cls, *, algorithm: NodeAlgorithm) -> Node:
        """Fetches the best node based on an NodeAlgorithm.
         This option is preferred if you want to choose the best node
         from a multi-node setup using either the node's latency
         or the node's voice region.
         Use NodeAlgorithm.BY_PING if you want to get the best node
         based on the node's latency.
         Use NodeAlgorithm.by_region if you want to get the best node
         based on the node's voice region. This method will only work
         if you set a voice region when you create a node.
         Use NodeAlgorithm.BY_PLAYERS if you want to get the best node
         based on how players it has. This method will return a node with
         the least amount of players
        """
        available_nodes = [node for node in cls._nodes.values() if node._available]

        if not available_nodes:
            raise NoNodesAvailable("There are no nodes available.")

        if algorithm == NodeAlgorithm.BY_PING:
            tested_nodes = {node: node.latency for node in available_nodes}
            return min(tested_nodes, key=tested_nodes.get)

        elif algorithm == NodeAlgorithm.BY_PLAYERS:
            tested_nodes = {node: len(node.players.keys()) for node in available_nodes}
            return min(tested_nodes, key=tested_nodes.get)

    @classmethod
    def get_node(cls, *, identifier: str = None, exclude: Node = None) -> Node:
        """Fetches a node from the node pool using it's identifier.
           If no identifier is provided, it will choose the node with the fewest players.
           Nodes that are down (or the `exclude` node) are never returned.
        """

        available_nodes = { node
            for _, node in cls._nodes.items()
            if node.is_connected and node._available and node is not exclude
        }

        if identifier:
            available_nodes = { node for node in available_nodes if node._identifier == identifier }

        if not available_nodes:
            raise NoNodesAvailable("There are no nodes available.")

        nodes = {node: len(node.players.keys()) for node in available_nodes}
        return min(nodes, key=nodes.get)

    @classmethod
    async def create_node(
        cls,
        *,
        bot: Client,
        host: str,
        port: str,
        password: str,
        identifier: str,
        secure: bool = False,
        heartbeat: int = 30,
        yt_ratelimit: dict = None,
        session: Optional[aiohttp.ClientSession] = None,
        resume_key: Optional[str] = None,
        logger: Optional[logging.Logger] = None
    ) -> Node:
        """Creates a Node object to be then added into the node pool.
        """
        if identifier in cls._nodes.keys():
            raise NodeCreationError(f"A node with identifier '{identifier}' already exists.")
        
        if not logger:
            logger = logging.getLogger("vocard")
            
        node = Node(
            pool=cls, bot=bot, host=host, port=port, password=password,
            identifier=identifier, secure=secure, heartbeat=heartbeat, yt_ratelimit=yt_ratelimit,
            session=session, resume_key=resume_key, logger=logger
        )

        cls._nodes[node._identifier] = node
        try:
            await node.connect()
        except Exception as e:
            # Don't drop the node forever: keep it in the pool and retry in the background.
            node._available = False
            node._task = bot.loop.create_task(node._reconnect_loop())
            logger.warning(f"Node [{identifier}] is offline, will keep retrying in the background. ({e})")
        return node