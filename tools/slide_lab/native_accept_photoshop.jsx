// Invoke via Photoshop's native do javascript command, only on a disposable copy.
// Never alter application-wide dialog settings, active user documents or preferences.
(function (path) {
    var copy = new File(path);
    if (app.documents.length || !/^af-check-[0-9a-f]{32}\.psd$/i.test(copy.name)) {
        throw Error("Unexpected document state");
    }
    function check(doc) {
        if (doc.fullName.fsName !== copy.fsName || doc.layers.length !== 3) {
            throw Error("Wrong asset or layer count");
        }
    }
    var asset = app.open(copy);
    check(asset);
    if (!asset.layers[0].visible || !asset.layers[1].visible) {
        throw Error("Unexpected layer state");
    }
    asset.layers[0].visible = false;
    asset.save();
    asset.close(SaveOptions.DONOTSAVECHANGES);
    var restored = app.open(copy);
    check(restored);
    var persisted = !restored.layers[0].visible && restored.layers[1].visible;
    restored.close(SaveOptions.DONOTSAVECHANGES);
    return persisted ? "reopened" : "failed";
})(arguments[0]);
