// AETHER Android Binder surface.
//
// Keep this interface small and stable: every method is a capability boundary.
// The service enforces policy; the client is untrusted.

package os.aether;

interface IAetherService {
    /** Run a natural-language request. Returns a JSON RuntimeResult. */
    String ask(String text, boolean approve);

    /** Full runtime status as JSON. */
    String status();

    /** Component health as JSON. */
    String health();

    /** Signed, versioned cross-device state bundle. */
    byte[] exportState();

    /** Merge a signed bundle; throws on version or signature failure. */
    void importState(in byte[] bundle);

    /** Runtime version and codename. */
    String version();
}
