using System.Net;
using System.Text;

namespace Cosmos.Orbital.Testing;

/// <summary>Decides what happens to the n-th request on an edge (pass through, delay, fail, ...).</summary>
public delegate Task<HttpResponseMessage> TransportStep(int index, HttpRequestMessage request, Func<Task<HttpResponseMessage>> deliver, CancellationToken ct);

/// <summary>A Remote transport that dispatches to the callee in-process, with an optional fault step.</summary>
public sealed class InMemoryTransport(OrbitalRuntime runtime, TransportStep? step = null) : HttpMessageHandler
{
    private int _count = -1;

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(request);
        var index = Interlocked.Increment(ref _count);
        var body = request.Content is null ? "{}" : await request.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        var segments = request.RequestUri!.AbsolutePath.Trim('/').Split('/');
        if (segments.Length != 3 || segments[0] != "orbital")
        {
            return new HttpResponseMessage(HttpStatusCode.NotFound);
        }

        async Task<HttpResponseMessage> Deliver()
        {
            var json = await new OrbitalDispatcher(runtime).DispatchAsync(segments[1], segments[2], body, cancellationToken).ConfigureAwait(false);
            return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(json, Encoding.UTF8, "application/json") };
        }

        return step is null ? await Deliver().ConfigureAwait(false) : await step(index, request, Deliver, cancellationToken).ConfigureAwait(false);
    }
}
