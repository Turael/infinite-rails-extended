using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using Newtonsoft.Json;

// One local consumer. All Unity state is captured by the main thread.
internal sealed class LocalEndpoint
{
    TcpListener listener;
    volatile bool running;
    TcpClient active;
    object latest;
    string key;
    Action<string> receive;
    static readonly Encoding Utf8 = new UTF8Encoding(false, true);

    public int Start(int port, string token, Action<string> onReply)
    {
        key = token;
        receive = onReply;
        listener = new TcpListener(IPAddress.Loopback, port);
        listener.Start(1);
        running = true;
        new Thread(Run) { IsBackground = true }.Start();
        return ((IPEndPoint)listener.LocalEndpoint).Port;
    }

    public void Publish(object snapshot)
    {
        Interlocked.Exchange(ref latest, snapshot);
    }

    public void Clear()
    {
        Interlocked.Exchange(ref latest, null);
    }

    public void Stop()
    {
        running = false;
        listener.Stop();
        var client = Interlocked.Exchange(ref active, null);
        if (client != null)
            client.Close();
    }

    void Run()
    {
        while (running)
        {
            try
            {
                using (var client = listener.AcceptTcpClient())
                {
                    Interlocked.Exchange(ref active, client);
                    if (!running)
                        return;
                    client.ReceiveTimeout = 3000;
                    client.SendTimeout = 3000;
                    client.NoDelay = true;
                    using (var stream = client.GetStream()) using (
                        var reader = new StreamReader(
                            stream, Utf8, false)) using (var writer = new StreamWriter(stream, Utf8))
                    {
                        writer.NewLine = "\n";
                        writer.AutoFlush = true;
                        if (ReadLine(reader, 64) != key)
                            continue;
                        writer.WriteLine("{\"protocol\":1}");
                        while (running)
                        {
                            var snapshot = Interlocked.Exchange(ref latest, null);
                            if (snapshot == null)
                            {
                                if (client.Client.Poll(50000, SelectMode.SelectRead))
                                    break;
                                continue;
                            }
                            writer.WriteLine(JsonConvert.SerializeObject(snapshot, Formatting.None));
                            var reply = ReadLine(reader, 65536);
                            if (reply.Length > 0)
                                receive(reply);
                        }
                    }
                }
            }
            catch (IOException)
            {
            }
            catch (SocketException)
            {
            }
            catch (ObjectDisposedException)
            {
            }
            catch (JsonException)
            {
            }
            catch (InvalidDataException)
            {
            }
            catch (DecoderFallbackException)
            {
            }
            finally
            {
                Interlocked.Exchange(ref active, null);
            }
        }
    }

    static string ReadLine(StreamReader input, int limit)
    {
        var line = new StringBuilder();
        while (true)
        {
            int c = input.Read();
            if (c < 0)
                throw new EndOfStreamException();
            if (c == 10)
                return line.ToString().TrimEnd('\r');
            if (line.Length >= limit)
                throw new InvalidDataException();
            line.Append((char)c);
        }
    }
}
