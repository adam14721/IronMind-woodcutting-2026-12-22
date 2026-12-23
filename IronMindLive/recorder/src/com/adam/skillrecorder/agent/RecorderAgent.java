package com.adam.skillrecorder.agent;

import java.io.File;
import java.lang.instrument.Instrumentation;

/**
 * Lets the RuneLite client that RSProx launches find the Skill Recorder plugin.
 *
 * Started with -javaagent:skill-recorder-3.jar (via JAVA_TOOL_OPTIONS). Java already puts an
 * agent's jar on the system class path. This also adds it to java.class.path, because that
 * property is what RuneLite reads when it looks for its built-in plugins. It changes nothing
 * else, so in any other Java program it has no effect.
 */
public final class RecorderAgent
{
	private RecorderAgent()
	{
	}

	public static void premain(String args, Instrumentation inst)
	{
		try
		{
			String jar = new File(RecorderAgent.class.getProtectionDomain().getCodeSource().getLocation().toURI()).getPath();
			String cp = System.getProperty("java.class.path", "");
			if (!cp.contains(jar))
			{
				System.setProperty("java.class.path", cp.isEmpty() ? jar : cp + File.pathSeparator + jar);
			}
		}
		catch (Exception e)
		{
			// Never stop the host program from starting.
		}
	}
}
