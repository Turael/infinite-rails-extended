using System;
using System.Threading;
class Harness
{
    static void Main()
    {
        var server = new LocalEndpoint();
        int port = server.Start(0, "test", line => Console.WriteLine(line));
        Console.WriteLine(port);
        for (int i = 0; i < 200; i++)
        {
            server.Publish(new { trains = new int[0], counter = i });
            Thread.Sleep(50);
        }
        server.Stop();
    }
}
