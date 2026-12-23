package net.runelite.client.plugins.skillrecorder;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import lombok.extern.slf4j.Slf4j;

/**
 * Sends JSON lines to programs on THIS PC only (bound to 127.0.0.1). It only sends; anything a
 * reader writes back is ignored. Nothing here touches the game.
 */
@Slf4j
class LiveFeed
{
	private final int port;
	private ServerSocket server;
	private final List<Socket> readers = new CopyOnWriteArrayList<>();
	private final ExecutorService sender = Executors.newSingleThreadExecutor(r ->
	{
		Thread t = new Thread(r, "skill-recorder-feed");
		t.setDaemon(true);
		return t;
	});

	LiveFeed(int port)
	{
		this.port = port;
	}

	void start()
	{
		try
		{
			server = new ServerSocket(port, 4, InetAddress.getLoopbackAddress());
		}
		catch (IOException e)
		{
			log.warn("Skill recorder live feed could not listen on 127.0.0.1:{}", port, e);
			return;
		}
		Thread accept = new Thread(() ->
		{
			while (server != null && !server.isClosed())
			{
				try
				{
					Socket s = server.accept();
					s.setTcpNoDelay(true);
					readers.add(s);
					log.info("Skill recorder live feed: reader connected from {}", s.getRemoteSocketAddress());
				}
				catch (IOException e)
				{
					// closed
				}
			}
		}, "skill-recorder-feed-accept");
		accept.setDaemon(true);
		accept.start();
		log.info("Skill recorder live feed on 127.0.0.1:{}", port);
	}

	boolean hasReaders()
	{
		return !readers.isEmpty();
	}

	void send(String jsonLine)
	{
		if (readers.isEmpty())
		{
			return;
		}
		final byte[] bytes = (jsonLine + "\n").getBytes(StandardCharsets.UTF_8);
		sender.submit(() ->
		{
			for (Socket s : readers)
			{
				try
				{
					OutputStream o = s.getOutputStream();
					o.write(bytes);
					o.flush();
				}
				catch (IOException e)
				{
					readers.remove(s);
					try
					{
						s.close();
					}
					catch (IOException ignored)
					{
					}
				}
			}
		});
	}

	void stop()
	{
		try
		{
			if (server != null)
			{
				server.close();
			}
		}
		catch (IOException ignored)
		{
		}
		server = null;
		for (Socket s : readers)
		{
			try
			{
				s.close();
			}
			catch (IOException ignored)
			{
			}
		}
		readers.clear();
		sender.shutdownNow();
	}
}
