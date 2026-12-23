package net.runelite.client.plugins.skillrecorder;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.inject.Provides;
import java.io.BufferedWriter;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;
import net.runelite.api.widgets.Widget;
import net.runelite.client.ui.DrawManager;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.inject.Inject;
import lombok.extern.slf4j.Slf4j;
import net.runelite.api.Actor;
import net.runelite.api.ChatMessageType;
import net.runelite.api.Client;
import net.runelite.api.GameObject;
import net.runelite.api.GameState;
import net.runelite.api.Item;
import net.runelite.api.ItemContainer;
import net.runelite.api.NPC;
import net.runelite.api.ObjectComposition;
import net.runelite.api.Player;
import net.runelite.api.Scene;
import net.runelite.api.Skill;
import net.runelite.api.Tile;
import net.runelite.api.coords.WorldPoint;
import net.runelite.api.events.ChatMessage;
import net.runelite.api.events.GameObjectDespawned;
import net.runelite.api.events.GameObjectSpawned;
import net.runelite.api.events.GameStateChanged;
import net.runelite.api.events.GameTick;
import net.runelite.api.events.HitsplatApplied;
import net.runelite.api.events.ItemContainerChanged;
import net.runelite.api.events.MenuOptionClicked;
import net.runelite.api.events.NpcDespawned;
import net.runelite.api.events.NpcSpawned;
import net.runelite.api.events.StatChanged;
import net.runelite.client.RuneLite;
import net.runelite.client.callback.ClientThread;
import net.runelite.client.config.ConfigManager;
import net.runelite.client.eventbus.Subscribe;
import net.runelite.client.events.ConfigChanged;
import net.runelite.client.plugins.Plugin;
import net.runelite.client.plugins.PluginDescriptor;

/**
 * Passive recorder for your own skilling (woodcutting and mining to start).
 *
 * It only listens to events the client already produces and writes them to a
 * JSON Lines file under .runelite/skill-recorder. It never sends input, never
 * changes menus, and never changes anything in the game.
 */
@Slf4j
@PluginDescriptor(
	name = "Skill Recorder",
	description = "Passively records your own woodcutting/mining sessions to a file",
	tags = {"recorder", "log", "woodcutting", "mining"}
)
public class SkillRecorderPlugin extends Plugin
{
	static final int FORMAT_VERSION = 1;
	/** Raised when the live feed gains fields, so readers can tell an old jar from a new one. */
	private static final int FEED_VERSION = 3;
	private static final int INVENTORY = 93;
	private static final int EQUIPMENT = 94;
	private static final int WEAPON_SLOT = 3;

	@Inject
	private Client client;

	@Inject
	private ClientThread clientThread;

	@Inject
	private Gson gson;

	@Inject
	private SkillRecorderConfig config;

	@Inject
	private DrawManager drawManager;

	private ExecutorService writerThread;
	private BufferedWriter out;
	private String lastSnapshot = "";

	// Screen capture: frames are saved next to the .jsonl, labelled from game data.
	private File frameDir;
	private int frameNo;
	private boolean frameRequested;
	private final java.util.List<Integer> pendingClicks = new java.util.ArrayList<>();
	private int clickCounter;
	// Trees, stumps, banks and rocks in the loaded scene, kept for frame labels.
	private final Map<WorldPoint, GameObject> labelObjects = new HashMap<>();
	private final Map<WorldPoint, java.util.List<net.runelite.api.TileItem>> groundItems = new HashMap<>();

	@Subscribe
	public void onItemSpawned(net.runelite.api.events.ItemSpawned e)
	{
		groundItems.computeIfAbsent(e.getTile().getWorldLocation(), k -> new java.util.ArrayList<>()).add(e.getItem());
	}

	@Subscribe
	public void onItemDespawned(net.runelite.api.events.ItemDespawned e)
	{
		java.util.List<net.runelite.api.TileItem> l = groundItems.get(e.getTile().getWorldLocation());
		if (l != null)
		{
			l.remove(e.getItem());
			if (l.isEmpty())
			{
				groundItems.remove(e.getTile().getWorldLocation());
			}
		}
	}

	@Provides
	SkillRecorderConfig provideConfig(ConfigManager configManager)
	{
		return configManager.getConfig(SkillRecorderConfig.class);
	}

	@Override
	protected void startUp()
	{
		writerThread = Executors.newSingleThreadExecutor();
		if (config.liveFeed())
		{
			feed = new LiveFeed(config.liveFeedPort());
			feed.start();
		}
	}

	@Override
	protected void shutDown()
	{
		closeFile();
		writerThread.shutdown();
		if (feed != null)
		{
			feed.stop();
			feed = null;
		}
	}

	// ---------------------------------------------------------------- live feed (127.0.0.1 only)

	private LiveFeed feed;
	private String lastHover = "";

	/** The feed only runs on the local RSMod server (world 1), never on a live world. */
	private boolean feedOn()
	{
		return feed != null && feed.hasReaders() && client.getGameState() == GameState.LOGGED_IN
			&& client.getWorld() == 1;
	}

	private void feedState()
	{
		JsonObject o = base("state");
		o.addProperty("world", client.getWorld());
		o.addProperty("feed", FEED_VERSION);
		addPlayer(o);
		o.add("trees", feedTrees());
		o.add("labels", frameLabels());
		ItemContainer inv = client.getItemContainer(INVENTORY);
		JsonArray items = new JsonArray();
		if (inv != null)
		{
			Item[] all = inv.getItems();
			for (int slot = 0; slot < all.length; slot++)
			{
				if (all[slot].getId() >= 0 && all[slot].getQuantity() > 0)
				{
					JsonArray a = new JsonArray();
					a.add(slot);
					a.add(all[slot].getId());
					a.add(all[slot].getQuantity());
					items.add(a);
				}
			}
		}
		o.add("inv", items);
		try
		{
			java.awt.Point p = client.getCanvas().getLocationOnScreen();
			o.addProperty("canvas_sx", p.x);
			o.addProperty("canvas_sy", p.y);
		}
		catch (Exception ignored)
		{
			// canvas not showing
		}
		feed.send(gson.toJson(o));
	}

	/** Where you stand, what you're doing and your Woodcutting XP (added for IronMind Live). */
	private void addPlayer(JsonObject o)
	{
		Player me = client.getLocalPlayer();
		if (me == null)
		{
			return;
		}
		addPoint(o, me.getWorldLocation());
		o.addProperty("anim", me.getAnimation());
		o.addProperty("moving", me.getPoseAnimation() != me.getIdlePoseAnimation());
		o.addProperty("wc_xp", client.getSkillExperience(Skill.WOODCUTTING));
		o.addProperty("wc_lvl", client.getRealSkillLevel(Skill.WOODCUTTING));
		// For tick manipulation: your health, and what decides when you fight back.
		o.addProperty("hp", client.getBoostedSkillLevel(Skill.HITPOINTS));
		o.addProperty("hp_max", client.getRealSkillLevel(Skill.HITPOINTS));
		ItemContainer worn = client.getItemContainer(EQUIPMENT);
		Item weapon = worn == null ? null : worn.getItem(WEAPON_SLOT);
		o.addProperty("weapon", weapon == null ? -1 : weapon.getId());
		o.addProperty("style", client.getVarpValue(43));
		o.addProperty("retaliate", client.getVarpValue(172) == 0);
	}

	/**
	 * Every tree and stump within 20 tiles, on screen or not. "box" is only there when it is on
	 * screen. sx/sy is the south-west tile, which is what a click on the object carries.
	 */
	private JsonArray feedTrees()
	{
		JsonArray out = new JsonArray();
		Player me = client.getLocalPlayer();
		if (me == null)
		{
			return out;
		}
		WorldPoint here = me.getWorldLocation();
		java.awt.Rectangle canvas = new java.awt.Rectangle(0, 0, client.getCanvasWidth(), client.getCanvasHeight());
		for (GameObject go : labelObjects.values())
		{
			WorldPoint wp = go.getWorldLocation();
			if (wp.getPlane() != here.getPlane() || wp.distanceTo2D(here) > 20)
			{
				continue;
			}
			ObjectComposition c = client.getObjectDefinition(go.getId());
			if (c != null && c.getImpostorIds() != null)
			{
				c = c.getImpostor();
			}
			String cls = c == null ? null : labelClass(c.getName());
			if (!"tree".equals(cls) && !"stump".equals(cls))
			{
				continue;
			}
			JsonObject o = new JsonObject();
			o.addProperty("class", cls);
			o.addProperty("name", c.getName());
			o.addProperty("id", go.getId());
			o.addProperty("x", wp.getX());
			o.addProperty("y", wp.getY());
			o.addProperty("sx", go.getSceneMinLocation().getX() + client.getBaseX());
			o.addProperty("sy", go.getSceneMinLocation().getY() + client.getBaseY());
			o.addProperty("w", go.sizeX());
			o.addProperty("h", go.sizeY());
			JsonArray acts = new JsonArray();
			if (c.getActions() != null)
			{
				for (String a : c.getActions())
				{
					if (a != null)
					{
						acts.add(a);
					}
				}
			}
			o.add("acts", acts);
			java.awt.Shape s = go.getClickbox();
			if (s != null && s.getBounds().intersects(canvas))
			{
				o.add("box", box(s.getBounds()));
			}
			out.add(o);
		}
		return out;
	}

	@Subscribe
	public void onBeforeRender(net.runelite.api.events.BeforeRender e)
	{
		if (!feedOn())
		{
			return;
		}
		net.runelite.api.MenuEntry[] entries = client.getMenuEntries();
		net.runelite.api.Point m = client.getMouseCanvasPosition();
		String option = "";
		String target = "";
		int id = -1;
		int ox = -1;
		int oy = -1;
		if (entries != null && entries.length > 0)
		{
			net.runelite.api.MenuEntry top = entries[entries.length - 1];
			option = top.getOption();
			target = top.getTarget();
			id = top.getIdentifier();
			ox = top.getParam0();
			oy = top.getParam1();
		}
		int mx = m == null ? -1 : m.getX();
		int my = m == null ? -1 : m.getY();
		String key = option + "|" + target + "|" + id + "|" + ox + "|" + oy + "|" + mx + "|" + my + "|" + client.isMenuOpen();
		if (key.equals(lastHover))
		{
			return;
		}
		lastHover = key;
		JsonObject o = base("hover");
		o.addProperty("option", option);
		o.addProperty("target", target);
		// Which object the left-click is on: its id and south-west tile (or the slot, for items).
		o.addProperty("id", id);
		o.addProperty("p0", ox);
		o.addProperty("p1", oy);
		o.addProperty("sx", ox + client.getBaseX());
		o.addProperty("sy", oy + client.getBaseY());
		o.addProperty("mx", mx);
		o.addProperty("my", my);
		o.addProperty("menu_open", client.isMenuOpen());
		feed.send(gson.toJson(o));
	}

	// ---------------------------------------------------------------- file

	private boolean isActive()
	{
		return config.recording() && client.getGameState() == GameState.LOGGED_IN;
	}

	private void openFileIfNeeded()
	{
		if (out != null || !isActive())
		{
			return;
		}
		File dir = new File(RuneLite.RUNELITE_DIR, "skill-recorder");
		String style = config.style().name().toLowerCase();
		String baseName = new SimpleDateFormat("yyyy-MM-dd_HH-mm-ss").format(new Date()) + "_" + style;
		File file = new File(dir, baseName + ".jsonl");
		frameDir = new File(dir, baseName + "_frames");
		frameNo = 0;
		try
		{
			Files.createDirectories(dir.toPath());
			if (config.captureFrames())
			{
				Files.createDirectories(frameDir.toPath());
			}
			out = Files.newBufferedWriter(file.toPath(), StandardCharsets.UTF_8);
		}
		catch (IOException e)
		{
			log.warn("Skill recorder could not open {}", file, e);
			out = null;
			return;
		}
		JsonObject header = base("session_start");
		header.addProperty("format", FORMAT_VERSION);
		header.addProperty("style", style);
		header.addProperty("phase", config.phase().name().toLowerCase());
		header.addProperty("world", client.getWorld());
		writeRaw(header);
		writeContainer(INVENTORY, "inventory");
		writeContainer(EQUIPMENT, "equipment");
		writeAllStats();
		writeNearbyObjects();
		log.info("Skill recorder writing to {}", file);
	}

	private void closeFile()
	{
		if (out == null)
		{
			return;
		}
		writeRaw(base("session_end"));
		final BufferedWriter w = out;
		out = null;
		lastSnapshot = "";
		frameRequested = false;
		pendingClicks.clear();
		writerThread.submit(() ->
		{
			try
			{
				w.close();
			}
			catch (IOException e)
			{
				log.warn("Skill recorder close failed", e);
			}
		});
	}

	private void writeRaw(JsonObject o)
	{
		final BufferedWriter w = out;
		if (w == null)
		{
			return;
		}
		final String line = gson.toJson(o);
		writerThread.submit(() ->
		{
			try
			{
				w.write(line);
				w.newLine();
				w.flush();
			}
			catch (IOException e)
			{
				log.warn("Skill recorder write failed", e);
			}
		});
	}

	private void write(JsonObject o)
	{
		openFileIfNeeded();
		writeRaw(o);
	}

	// ---------------------------------------------------------------- helpers

	private JsonObject base(String type)
	{
		JsonObject o = new JsonObject();
		o.addProperty("t", type);
		o.addProperty("tick", client.getTickCount());
		o.addProperty("ms", System.currentTimeMillis());
		return o;
	}

	private static void addPoint(JsonObject o, WorldPoint wp)
	{
		o.addProperty("x", wp.getX());
		o.addProperty("y", wp.getY());
		o.addProperty("p", wp.getPlane());
	}

	private boolean nearMe(WorldPoint wp)
	{
		Player me = client.getLocalPlayer();
		return me != null && wp.getPlane() == me.getWorldLocation().getPlane()
			&& wp.distanceTo2D(me.getWorldLocation()) <= config.objectRadius();
	}

	private String objectName(int id)
	{
		ObjectComposition c = client.getObjectDefinition(id);
		if (c == null)
		{
			return null;
		}
		if (c.getImpostorIds() != null && c.getImpostor() != null)
		{
			return c.getImpostor().getName();
		}
		return c.getName();
	}

	// ---------------------------------------------------------------- events

	@Subscribe
	public void onConfigChanged(ConfigChanged e)
	{
		if (!"skillrecorder".equals(e.getGroup()))
		{
			return;
		}
		if ("phase".equals(e.getKey()))
		{
			clientThread.invokeLater(() ->
			{
				if (out != null)
				{
					JsonObject o = base("phase");
					o.addProperty("phase", config.phase().name().toLowerCase());
					writeRaw(o);
				}
			});
			return;
		}
		if (!"recording".equals(e.getKey()))
		{
			return;
		}
		clientThread.invokeLater(() ->
		{
			if (config.recording())
			{
				openFileIfNeeded();
			}
			else
			{
				closeFile();
			}
		});
	}

	@Subscribe
	public void onGameStateChanged(GameStateChanged e)
	{
		if (e.getGameState() == GameState.LOGIN_SCREEN || e.getGameState() == GameState.HOPPING)
		{
			closeFile();
		}
		if (e.getGameState() == GameState.LOADING || e.getGameState() == GameState.LOGIN_SCREEN)
		{
			labelObjects.clear();
			groundItems.clear();
		}
	}

	@Subscribe
	public void onGameTick(GameTick e)
	{
		Player me = client.getLocalPlayer();
		if (me != null && feedOn())
		{
			feedState();
		}
		if (me == null || !isActive())
		{
			return;
		}
		if (config.captureFrames() && out != null
			&& client.getTickCount() % Math.max(1, config.frameEveryTicks()) == 0)
		{
			requestFrame(null);
		}
		WorldPoint wp = me.getWorldLocation();
		Actor target = me.getInteracting();
		String snap = wp.getX() + "," + wp.getY() + "," + wp.getPlane() + "," + me.getAnimation()
			+ "," + (target == null ? "" : target.getName()) + "," + client.getEnergy() / 100;
		boolean tickStyle = config.style() == SkillRecorderConfig.Style.TICK2_TEAKS
			|| config.style() == SkillRecorderConfig.Style.TICK_WOODCUTTING
			|| config.style() == SkillRecorderConfig.Style.TICK_GRANITE;
		if (snap.equals(lastSnapshot) && !tickStyle && !config.everyTick())
		{
			return;
		}
		lastSnapshot = snap;
		JsonObject o = base("pos");
		addPoint(o, wp);
		o.addProperty("region", wp.getRegionID());
		o.addProperty("anim", me.getAnimation());
		o.addProperty("run", client.getEnergy() / 100);
		o.addProperty("pose", me.getPoseAnimation());
		ItemContainer inv = client.getItemContainer(INVENTORY);
		if (inv != null)
		{
			o.addProperty("free", 28 - inv.count());
		}
		if (target != null)
		{
			o.addProperty("target", target.getName());
		}
		// NPCs currently attacking/targeting you (the 2-tick setup needs two birds on you).
		JsonArray attackers = new JsonArray();
		for (NPC npc : client.getNpcs())
		{
			if (npc != null && npc.getInteracting() == me)
			{
				JsonObject a = new JsonObject();
				a.addProperty("name", npc.getName());
				a.addProperty("idx", npc.getIndex());
				addPoint(a, npc.getWorldLocation());
				attackers.add(a);
			}
		}
		if (attackers.size() > 0)
		{
			o.add("attackers", attackers);
		}
		o.addProperty("auto_retaliate", client.getVarpValue(172) == 0);
		write(o);
	}

	@Subscribe
	public void onHitsplatApplied(HitsplatApplied e)
	{
		if (e.getActor() != client.getLocalPlayer())
		{
			return;
		}
		JsonObject o = base("hitsplat");
		o.addProperty("amount", e.getHitsplat().getAmount());
		o.addProperty("type", e.getHitsplat().getHitsplatType());
		if (feedOn())
		{
			feed.send(gson.toJson(o));
		}
		if (isActive())
		{
			write(o);
		}
	}

	@Subscribe
	public void onMenuOptionClicked(MenuOptionClicked e)
	{
		if (!isActive())
		{
			return;
		}
		JsonObject o = base("click");
		o.addProperty("option", e.getMenuOption());
		o.addProperty("target", e.getMenuTarget());
		o.addProperty("action", String.valueOf(e.getMenuAction()));
		o.addProperty("id", e.getId());
		o.addProperty("p0", e.getParam0());
		o.addProperty("p1", e.getParam1());
		o.addProperty("item", e.getItemId());
		Player me = client.getLocalPlayer();
		if (me != null)
		{
			addPoint(o, me.getWorldLocation());
		}
		// Where the mouse was (canvas pixels) and which ground tile was under it.
		net.runelite.api.Point mouse = client.getMouseCanvasPosition();
		if (mouse != null)
		{
			o.addProperty("mx", mouse.getX());
			o.addProperty("my", mouse.getY());
		}
		Tile tile = client.getSelectedSceneTile();
		if (tile != null)
		{
			WorldPoint tp = tile.getWorldLocation();
			o.addProperty("tile_x", tp.getX());
			o.addProperty("tile_y", tp.getY());
		}
		// Adam holds Shift on ground clicks so the left-click is "Walk here", not "Take" on dropped logs.
		o.addProperty("shift", client.isKeyPressed(net.runelite.api.KeyCode.KC_SHIFT));
		int clickNo = ++clickCounter;
		o.addProperty("click_no", clickNo);
		write(o);
		if (config.captureFrames() && config.frameOnClick())
		{
			requestFrame(clickNo);
		}
	}

	@Subscribe
	public void onItemContainerChanged(ItemContainerChanged e)
	{
		if (!isActive())
		{
			return;
		}
		if (e.getContainerId() == INVENTORY)
		{
			openFileIfNeeded();
			writeContainer(INVENTORY, "inventory");
		}
		else if (e.getContainerId() == EQUIPMENT)
		{
			openFileIfNeeded();
			writeContainer(EQUIPMENT, "equipment");
		}
	}

	private void writeContainer(int id, String type)
	{
		ItemContainer c = client.getItemContainer(id);
		JsonObject o = base(type);
		JsonArray items = new JsonArray();
		if (c != null)
		{
			Item[] all = c.getItems();
			for (int slot = 0; slot < all.length; slot++)
			{
				Item it = all[slot];
				if (it.getId() < 0 || it.getQuantity() <= 0)
				{
					continue;
				}
				JsonObject i = new JsonObject();
				i.addProperty("slot", slot);
				i.addProperty("id", it.getId());
				i.addProperty("qty", it.getQuantity());
				i.addProperty("name", client.getItemDefinition(it.getId()).getName());
				items.add(i);
			}
		}
		o.add("items", items);
		writeRaw(o);
	}

	private void writeAllStats()
	{
		JsonObject o = base("stats");
		JsonObject s = new JsonObject();
		for (Skill skill : Skill.values())
		{
			JsonObject v = new JsonObject();
			v.addProperty("xp", client.getSkillExperience(skill));
			v.addProperty("lvl", client.getRealSkillLevel(skill));
			v.addProperty("boosted", client.getBoostedSkillLevel(skill));
			s.add(skill.getName(), v);
		}
		o.add("skills", s);
		writeRaw(o);
	}

	/** Trees and rocks already standing when recording starts. */
	private void writeNearbyObjects()
	{
		Scene scene = client.getScene();
		Player me = client.getLocalPlayer();
		if (scene == null || me == null)
		{
			return;
		}
		int plane = me.getWorldLocation().getPlane();
		Tile[][] tiles = scene.getTiles()[plane];
		for (Tile[] row : tiles)
		{
			for (Tile tile : row)
			{
				if (tile == null)
				{
					continue;
				}
				for (GameObject go : tile.getGameObjects())
				{
					if (go != null && go.getSceneMinLocation().equals(tile.getSceneLocation()))
					{
						trackLabelObject(go, true);
						writeObject("obj_present", go);
					}
				}
			}
		}
	}

	@Subscribe
	public void onStatChanged(StatChanged e)
	{
		if (!isActive())
		{
			return;
		}
		JsonObject o = base("stat");
		o.addProperty("skill", e.getSkill().getName());
		o.addProperty("xp", e.getXp());
		o.addProperty("lvl", e.getLevel());
		o.addProperty("boosted", e.getBoostedLevel());
		write(o);
	}

	@Subscribe
	public void onChatMessage(ChatMessage e)
	{
		// Only game/system messages: no other players' chat is recorded.
		ChatMessageType type = e.getType();
		if (feedOn() && (type == ChatMessageType.GAMEMESSAGE || type == ChatMessageType.SPAM
			|| type == ChatMessageType.ENGINE))
		{
			JsonObject f = base("msg");
			f.addProperty("msg", e.getMessage());
			feed.send(gson.toJson(f));
		}
		if (!isActive() || (type != ChatMessageType.GAMEMESSAGE && type != ChatMessageType.SPAM
			&& type != ChatMessageType.MESBOX))
		{
			return;
		}
		JsonObject o = base("chat");
		o.addProperty("type", type.name());
		o.addProperty("msg", e.getMessage());
		write(o);
	}

	@Subscribe
	public void onGameObjectSpawned(GameObjectSpawned e)
	{
		trackLabelObject(e.getGameObject(), true);
		writeObject("obj_spawn", e.getGameObject());
	}

	@Subscribe
	public void onGameObjectDespawned(GameObjectDespawned e)
	{
		trackLabelObject(e.getGameObject(), false);
		writeObject("obj_despawn", e.getGameObject());
	}

	// ---------------------------------------------------------------- frames

	/** tree / stump / bank / rock, or null if the object isn't something we label. */
	private static String labelClass(String name)
	{
		if (name == null)
		{
			return null;
		}
		String n = name.toLowerCase();
		if (n.contains("stump"))
		{
			return "stump";
		}
		if (n.contains("tree") || n.equals("oak") || n.equals("willow") || n.equals("maple")
			|| n.equals("yew") || n.equals("magic") || n.equals("teak") || n.equals("mahogany"))
		{
			return "tree";
		}
		if (n.contains("bank") || n.contains("deposit box"))
		{
			return "bank";
		}
		if (n.equals("rocks") || n.contains("crystals") || n.contains("granite"))
		{
			return "rock";
		}
		return null;
	}

	private void trackLabelObject(GameObject go, boolean spawned)
	{
		if (spawned)
		{
			if (labelClass(objectName(go.getId())) != null)
			{
				labelObjects.put(go.getWorldLocation(), go);
			}
		}
		else if (labelObjects.get(go.getWorldLocation()) == go)
		{
			labelObjects.remove(go.getWorldLocation());
		}
	}

	private static JsonArray box(java.awt.Rectangle r)
	{
		JsonArray a = new JsonArray();
		a.add(r.x);
		a.add(r.y);
		a.add(r.width);
		a.add(r.height);
		return a;
	}

	/** Boxes (in canvas pixels) for labelled objects and inventory slots, as the game sees them now. */
	private JsonObject frameLabels()
	{
		java.awt.Rectangle canvas = new java.awt.Rectangle(0, 0, client.getCanvasWidth(), client.getCanvasHeight());
		JsonArray objs = new JsonArray();
		for (GameObject go : labelObjects.values())
		{
			java.awt.Shape s = go.getClickbox();
			if (s == null)
			{
				s = go.getConvexHull();
			}
			if (s == null)
			{
				continue;
			}
			java.awt.Rectangle r = s.getBounds();
			if (!r.intersects(canvas))
			{
				continue;
			}
			String name = objectName(go.getId());
			JsonObject o = new JsonObject();
			o.addProperty("class", labelClass(name));
			o.addProperty("name", name);
			o.addProperty("id", go.getId());
			o.addProperty("x", go.getWorldLocation().getX());
			o.addProperty("y", go.getWorldLocation().getY());
			o.add("box", box(r));
			objs.add(o);
		}

		// Items lying on the ground (e.g. dropped teak logs), boxed by their tile on screen.
		for (Map.Entry<WorldPoint, java.util.List<net.runelite.api.TileItem>> en : groundItems.entrySet())
		{
			net.runelite.api.coords.LocalPoint lp = net.runelite.api.coords.LocalPoint.fromWorld(client, en.getKey());
			if (lp == null || en.getValue().isEmpty())
			{
				continue;
			}
			java.awt.Polygon poly = net.runelite.api.Perspective.getCanvasTilePoly(client, lp);
			if (poly == null || !poly.getBounds().intersects(canvas))
			{
				continue;
			}
			for (net.runelite.api.TileItem ti : en.getValue())
			{
				JsonObject o = new JsonObject();
				o.addProperty("class", "ground_item");
				o.addProperty("name", client.getItemDefinition(ti.getId()).getName());
				o.addProperty("id", ti.getId());
				o.addProperty("qty", ti.getQuantity());
				o.addProperty("x", en.getKey().getX());
				o.addProperty("y", en.getKey().getY());
				o.add("box", box(poly.getBounds()));
				objs.add(o);
			}
		}

		JsonArray slots = new JsonArray();
		Widget invWidget = client.getWidget(149, 0);
		ItemContainer inv = client.getItemContainer(INVENTORY);
		if (invWidget != null && !invWidget.isHidden() && invWidget.getDynamicChildren() != null)
		{
			Widget[] kids = invWidget.getDynamicChildren();
			for (int slot = 0; slot < Math.min(28, kids.length); slot++)
			{
				Widget k = kids[slot];
				JsonObject o = new JsonObject();
				o.addProperty("slot", slot);
				Item it = inv == null ? null : inv.getItem(slot);
				o.addProperty("item", it == null ? -1 : it.getId());
				o.add("box", box(k.getBounds()));
				slots.add(o);
			}
		}

		JsonObject labels = new JsonObject();
		labels.addProperty("canvas_w", canvas.width);
		labels.addProperty("canvas_h", canvas.height);
		labels.add("objects", objs);
		labels.add("inventory_slots", slots);
		Player me = client.getLocalPlayer();
		if (me != null)
		{
			labels.addProperty("anim", me.getAnimation());
			java.awt.Shape hull = me.getConvexHull();
			if (hull != null)
			{
				labels.add("player_box", box(hull.getBounds()));
			}
			// The tile you stand on, as drawn on screen (ground clicks go here).
			java.awt.Polygon tilePoly = me.getLocalLocation() == null ? null
				: net.runelite.api.Perspective.getCanvasTilePoly(client, me.getLocalLocation());
			if (tilePoly != null)
			{
				labels.add("my_tile", box(tilePoly.getBounds()));
			}
		}
		return labels;
	}

	/** clickNo: the click this frame belongs to, or null for a timed frame. */
	private void requestFrame(Integer clickNo)
	{
		if (clickNo != null)
		{
			pendingClicks.add(clickNo);
		}
		if (frameRequested)
		{
			return; // the frame already on its way will carry this click too
		}
		frameRequested = true;
		final JsonObject labels = frameLabels();
		final int tick = client.getTickCount();
		final File dir = frameDir;
		final String fileName = String.format("%06d_t%d.jpg", frameNo++, tick);
		final int maxWidth = config.frameMaxWidth();
		drawManager.requestNextFrameListener(image ->
		{
			frameRequested = false;
			JsonArray clicks = new JsonArray();
			for (Integer c : pendingClicks)
			{
				clicks.add(c);
			}
			pendingClicks.clear();
			if (out == null || dir == null)
			{
				return;
			}
			int w = image.getWidth(null);
			int h = image.getHeight(null);
			double scale = w > maxWidth ? (double) maxWidth / w : 1.0;
			int sw = (int) Math.round(w * scale);
			int sh = (int) Math.round(h * scale);
			java.awt.image.BufferedImage rgb = new java.awt.image.BufferedImage(sw, sh,
				java.awt.image.BufferedImage.TYPE_INT_RGB);
			java.awt.Graphics2D g = rgb.createGraphics();
			g.setRenderingHint(java.awt.RenderingHints.KEY_INTERPOLATION,
				java.awt.RenderingHints.VALUE_INTERPOLATION_BILINEAR);
			g.drawImage(image, 0, 0, sw, sh, null);
			g.dispose();

			JsonObject o = base("frame");
			o.addProperty("tick", tick);
			o.addProperty("file", dir.getName() + "/" + fileName);
			o.addProperty("img_w", sw);
			o.addProperty("img_h", sh);
			o.add("labels", labels);
			if (clicks.size() > 0)
			{
				o.add("clicks", clicks);
			}
			writeRaw(o);

			writerThread.submit(() ->
			{
				try
				{
					javax.imageio.ImageIO.write(rgb, "jpg", new File(dir, fileName));
				}
				catch (IOException ex)
				{
					log.warn("Skill recorder frame write failed", ex);
				}
			});
		});
	}

	private void writeObject(String type, GameObject go)
	{
		if (!isActive())
		{
			return;
		}
		String name = objectName(go.getId());
		if (name == null || "null".equals(name))
		{
			return;
		}
		// Banks are kept at any distance in the loaded area, so their locations are known.
		String lower = name.toLowerCase();
		boolean bank = lower.contains("bank") || lower.contains("deposit box");
		if (!bank && !nearMe(go.getWorldLocation()))
		{
			return;
		}
		JsonObject o = base(type);
		o.addProperty("id", go.getId());
		o.addProperty("name", name);
		addPoint(o, go.getWorldLocation());
		write(o);
	}

	@Subscribe
	public void onNpcSpawned(NpcSpawned e)
	{
		writeNpc("npc_spawn", e.getNpc());
	}

	@Subscribe
	public void onNpcDespawned(NpcDespawned e)
	{
		writeNpc("npc_despawn", e.getNpc());
	}

	private void writeNpc(String type, NPC npc)
	{
		if (!isActive())
		{
			return;
		}
		boolean banker = npc.getName() != null && npc.getName().toLowerCase().contains("banker");
		if (!banker && !nearMe(npc.getWorldLocation()))
		{
			return;
		}
		JsonObject o = base(type);
		o.addProperty("id", npc.getId());
		o.addProperty("name", npc.getName());
		addPoint(o, npc.getWorldLocation());
		write(o);
	}
}
