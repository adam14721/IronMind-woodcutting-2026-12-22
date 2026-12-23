package net.runelite.client.plugins.skillrecorder;

import net.runelite.client.config.Config;
import net.runelite.client.config.ConfigGroup;
import net.runelite.client.config.ConfigItem;

@ConfigGroup("skillrecorder")
public interface SkillRecorderConfig extends Config
{
	@ConfigItem(
		keyName = "recording",
		name = "Recording",
		description = "Tick to record, untick to stop. Each start makes a new file.",
		position = 1
	)
	default boolean recording()
	{
		return false;
	}

	enum Style
	{
		TICK2_TEAKS,
		AFK_TREES,
		AFK_ROCKS,
		AFK_REDWOODS,
		TICK_WOODCUTTING,
		AMETHYST,
		TICK_GRANITE,
		OTHER
	}

	@ConfigItem(
		keyName = "style",
		name = "What you're doing",
		description = "Label written into the file and its name. Set it before ticking Recording.",
		position = 0
	)
	default Style style()
	{
		return Style.TICK2_TEAKS;
	}

	@ConfigItem(
		keyName = "everyTick",
		name = "Write every tick",
		description = "Write your position/animation every game tick, even if unchanged. Always on for the tick styles.",
		position = 3
	)
	default boolean everyTick()
	{
		return false;
	}

	@ConfigItem(
		keyName = "liveFeed",
		name = "Live feed (this PC only)",
		description = "Send what's on screen (object/tile/slot boxes, hovered option) to programs on 127.0.0.1. Only while logged in to world 1 (local server). Takes effect on restart of the plugin.",
		position = 20
	)
	default boolean liveFeed()
	{
		return true;
	}

	@ConfigItem(
		keyName = "liveFeedPort",
		name = "Live feed port",
		description = "127.0.0.1 port for the live feed",
		position = 21
	)
	default int liveFeedPort()
	{
		return 43620;
	}

	enum Phase
	{
		MAIN_LOOP,
		NPC_SETUP
	}

	@ConfigItem(
		keyName = "phase",
		name = "Phase",
		description = "Switch to NPC_SETUP while getting the birds on you, then MAIN_LOOP for the 2-tick chopping. Can change mid-recording.",
		position = 1
	)
	default Phase phase()
	{
		return Phase.NPC_SETUP;
	}

	@ConfigItem(
		keyName = "frameOnClick",
		name = "Frame on every click",
		description = "Also save a screen frame right after each click",
		position = 4
	)
	default boolean frameOnClick()
	{
		return true;
	}

	@ConfigItem(
		keyName = "captureFrames",
		name = "Save screen frames",
		description = "Save a picture of the game screen every few ticks, with tree/stump/bank boxes as labels",
		position = 4
	)
	default boolean captureFrames()
	{
		return true;
	}

	@ConfigItem(
		keyName = "frameEveryTicks",
		name = "Frame every N ticks",
		description = "1 = every tick (0.6s), 2 = every 1.2s. Lower means bigger folders.",
		position = 5
	)
	default int frameEveryTicks()
	{
		return 2;
	}

	@ConfigItem(
		keyName = "frameMaxWidth",
		name = "Frame max width (px)",
		description = "Frames wider than this are scaled down before saving",
		position = 6
	)
	default int frameMaxWidth()
	{
		return 960;
	}

	@ConfigItem(
		keyName = "objectRadius",
		name = "Object radius (tiles)",
		description = "Only record trees/rocks appearing or disappearing within this many tiles of you",
		position = 2
	)
	default int objectRadius()
	{
		return 15;
	}
}
